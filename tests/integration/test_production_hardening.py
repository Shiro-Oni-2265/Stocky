import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
import redis
from fastapi import FastAPI, HTTPException
from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from apps.api.deps import CurrentUser
from apps.api.middleware import RateLimitMiddleware
from apps.api.routers.inventory import InventoryAdjustmentRequest, adjust_inventory
from packages.domain.models import (
    InventorySnapshot,
    Organization,
    Product,
    PurchaseOrder,
    Store,
    Supplier,
    User,
)
from packages.inventory.purchasing import (
    create_draft_purchase_order,
    receive_purchase_order,
    transition_po_status,
)


def test_http_only_refresh_rotation_replay_detection_and_logout(client):
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "organization_name": "Hardening Retail Co",
            "business_type": "grocery",
            "full_name": "Tran Security",
            "email": "sec@example.com",
            "password": "Password123!",
            "preferred_locale": "vi",
            "store_name": "HQ Store",
        },
    )
    assert reg.status_code == 201
    cookie_header = reg.headers.get("set-cookie", "")
    assert "stocky_refresh_token=" in cookie_header
    assert "HttpOnly" in cookie_header
    old_refresh = client.cookies.get("stocky_refresh_token")
    assert old_refresh

    # 1. Valid rotation succeeds and returns a new refresh cookie
    r1 = client.post("/api/v1/auth/refresh", cookies={"stocky_refresh_token": old_refresh})
    assert r1.status_code == 200
    rotated_refresh = r1.cookies.get("stocky_refresh_token")
    assert rotated_refresh and rotated_refresh != old_refresh

    # New token authenticates protected endpoint
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {r1.json()['access_token']}"})
    assert me.status_code == 200

    # 2. Replaying old (already rotated) refresh token triggers family revocation!
    replay = client.post("/api/v1/auth/refresh", cookies={"stocky_refresh_token": old_refresh})
    assert replay.status_code == 401
    assert "replay" in replay.json()["detail"].lower()

    # The rotated token from the compromised family is now also revoked
    after_replay = client.post("/api/v1/auth/refresh", cookies={"stocky_refresh_token": rotated_refresh})
    assert after_replay.status_code == 401

    # 3. Re-login -> explicit logout revokes session cleanly
    login = client.post("/api/v1/auth/login", json={"email": "sec@example.com", "password": "Password123!"})
    assert login.status_code == 200
    rt_active = login.cookies.get("stocky_refresh_token")
    out = client.post("/api/v1/auth/logout", cookies={"stocky_refresh_token": rt_active})
    assert out.status_code == 200
    post_logout = client.post("/api/v1/auth/refresh", cookies={"stocky_refresh_token": rt_active})
    assert post_logout.status_code == 401


def test_redis_rate_limiter_and_circuit_breaker_fallback():
    class _FakePipe:
        def __init__(self, store, fail: bool):
            self.store = store
            self.fail = fail
            self.key = ""

        def incr(self, key: str):
            self.key = key

        def expire(self, _key: str, _ttl: int):
            return True

        def execute(self):
            if self.fail:
                raise redis.ConnectionError("Redis unreachable")
            self.store[self.key] = self.store.get(self.key, 0) + 1
            return [self.store[self.key], True]

    class _FakeRedis:
        def __init__(self):
            self.store: dict[str, int] = {}
            self.fail = False

        def pipeline(self):
            return _FakePipe(self.store, self.fail)

    fake_redis = _FakeRedis()
    mini = FastAPI()
    mini.add_middleware(RateLimitMiddleware, max_requests=2, window_seconds=60, redis_client=fake_redis, enable_redis=True)

    @mini.get("/ping")
    def _ping():
        return {"ok": True}

    tc = TestClient(mini)
    r1 = tc.get("/ping")
    assert r1.status_code == 200
    assert r1.headers["X-RateLimit-Backend"] == "redis"
    assert r1.headers["X-RateLimit-Remaining"] == "1"

    r2 = tc.get("/ping")
    assert r2.status_code == 200
    assert r2.headers["X-RateLimit-Remaining"] == "0"

    r3 = tc.get("/ping")
    assert r3.status_code == 429
    assert int(r3.headers["Retry-After"]) >= 1

    # Simulate Redis outage -> circuit breaker seamlessly serves via memory backend
    fake_redis.fail = True
    r_mem = tc.get("/ping")
    assert r_mem.status_code == 200
    assert r_mem.headers["X-RateLimit-Backend"] == "memory"


def test_postgres_row_locks_prevent_race_conditions_under_concurrency():
    pg_url = os.getenv(
        "STOCKY_PG_TEST_URL",
        "postgresql+psycopg://stocky:stocky@localhost:5435/stocky",
    )
    engine = create_engine(pg_url, pool_size=12, max_overflow=8, connect_args={"connect_timeout": 2})
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        engine.dispose()
        pytest.skip(f"PostgreSQL 16 test instance not reachable ({pg_url}): {exc}")

    # Verify schema is migrated on target Postgres instance
    with Session(engine) as s:
        has_org = s.execute(text("SELECT to_regclass('public.organizations')")).scalar()
        if not has_org:
            engine.dispose()
            pytest.skip("PostgreSQL target database has not been migrated yet.")

        slug = f"pg-conc-{uuid.uuid4().hex[:8]}"
        org = Organization(name="PG Concurrency Test Org", slug=slug)
        s.add(org)
        s.flush()
        user = User(
            organization_id=org.id,
            email=f"{slug}@example.com",
            full_name="PG Tester",
            password_hash="not-used-in-direct-concurrency-test",
            role="org_admin",
        )
        store = Store(organization_id=org.id, code="PG-S1", name="PG Store")
        sup = Supplier(organization_id=org.id, code="PG-SUP", name="PG Supplier")
        s.add_all([user, store, sup])
        s.flush()
        prod = Product(
            organization_id=org.id,
            supplier_id=sup.id,
            sku=f"PG-SKU-{uuid.uuid4().hex[:6]}",
            name="Concurrent Item",
            selling_price=Decimal("20000"),
            purchasing_cost=Decimal("10000"),
        )
        s.add(prod)
        s.flush()
        snap = InventorySnapshot(
            organization_id=org.id,
            store_id=store.id,
            product_id=prod.id,
            on_hand_qty=15,
            reserved_qty=0,
            incoming_qty=0,
        )
        s.add(snap)
        s.commit()

        org_id, store_id, sup_id, prod_id, user_id = org.id, store.id, sup.id, prod.id, user.id
        cu = CurrentUser(
            id=user_id,
            organization_id=org_id,
            email=user.email,
            full_name=user.full_name,
            role="org_admin",
            preferred_locale="vi",
        )

    try:
        # 1) 8 concurrent draft PO creations must generate 8 unique sequential PO numbers
        def _worker_create_po(_idx: int) -> str:
            with Session(engine) as sess:
                po = create_draft_purchase_order(
                    sess,
                    organization_id=org_id,
                    store_id=store_id,
                    supplier_id=sup_id,
                    items_payload=[{"product_id": prod_id, "ordered_qty": 4}],
                    user_id=user_id,
                )
                return po.po_number

        with ThreadPoolExecutor(max_workers=8) as pool:
            po_numbers = list(pool.map(_worker_create_po, range(8)))
        assert len(set(po_numbers)) == 8

        # 2) Create 1 PO of 10 units -> 4 duplicate idempotency_key threads + 4 competing partial receipt threads
        with Session(engine) as sess:
            po = create_draft_purchase_order(
                sess,
                organization_id=org_id,
                store_id=store_id,
                supplier_id=sup_id,
                items_payload=[{"product_id": prod_id, "ordered_qty": 10}],
                user_id=user_id,
            )
            transition_po_status(sess, org_id, po.id, "approved", user_id)
            transition_po_status(sess, org_id, po.id, "ordered", user_id)
            po_id = po.id

        def _worker_receive(idx: int) -> str:
            ikey = "same-dup-key" if idx < 4 else f"comp-{idx}"
            try:
                with Session(engine) as sess:
                    _p, replayed = receive_purchase_order(
                        sess,
                        organization_id=org_id,
                        po_id=po_id,
                        idempotency_key=ikey,
                        lines=[{"product_id": prod_id, "received_qty": 5}],
                        user_id=user_id,
                    )
                    return "replay" if replayed else "received"
            except HTTPException as exc:
                return f"http_{exc.status_code}"

        with ThreadPoolExecutor(max_workers=8) as pool:
            recv_outcomes = list(pool.map(_worker_receive, range(8)))

        assert recv_outcomes.count("received") == 2  # Exactly 5 + 5 = 10 received, never over-received
        with Session(engine) as sess:
            po_after = sess.get(PurchaseOrder, po_id)
            snap_after = sess.scalar(
                select(InventorySnapshot).where(
                    InventorySnapshot.organization_id == org_id,
                    InventorySnapshot.product_id == prod_id,
                )
            )
            assert po_after.status == "received"
            assert po_after.items[0].received_qty == 10
            assert snap_after.on_hand_qty == 25  # 15 + 10 = 25

        # 3) 8 parallel -5 stock deductions against 25 on-hand -> exactly 5 succeed, 3 rejected with 400!
        def _worker_deduct(_idx: int) -> int:
            try:
                with Session(engine) as sess:
                    adjust_inventory(
                        InventoryAdjustmentRequest(
                            store_id=store_id,
                            product_id=prod_id,
                            quantity_delta=-5,
                            movement_type="cycle_count",
                        ),
                        current_user=cu,
                        db=sess,
                    )
                return 201
            except HTTPException as exc:
                return exc.status_code

        with ThreadPoolExecutor(max_workers=8) as pool:
            adj_codes = list(pool.map(_worker_deduct, range(8)))

        assert adj_codes.count(201) == 5
        assert adj_codes.count(400) == 3
        with Session(engine) as sess:
            final_snap = sess.scalar(
                select(InventorySnapshot).where(
                    InventorySnapshot.organization_id == org_id,
                    InventorySnapshot.product_id == prod_id,
                )
            )
            assert final_snap.on_hand_qty == 0
    finally:
        with Session(engine) as sess:
            sess.execute(delete(Organization).where(Organization.id == org_id))
            sess.commit()
        engine.dispose()
