"""The business rules of this ready-made design. They are checked on every build."""

import uuid


def ok(r, status=200):
    assert r.status_code == status, r.text
    return r.json()


def refused(r, word, status=409):
    """The action is refused, and says why."""
    assert r.status_code == status and word in r.text, r.text


def unique():
    return uuid.uuid4().hex[:10]


def product(client, admin, stock=10, price=5):
    supplier = ok(client.post("/suppliers/", json={"name": "S", "email": f"{unique()}@example.com", "country": "X"}, headers=admin), 201)
    body = {"sku": unique(), "name": "Thing", "supplier_id": supplier["id"], "price": price, "stock_on_hand": stock, "stock_reserved": 0}
    return ok(client.post("/products/", json=body, headers=admin), 201)


def order(client, headers):
    me = ok(client.post("/customers/", json={"full_name": "Cus", "email": f"{unique()}@example.com", "city": "Y"}, headers=headers), 201)
    ok(client.post(f"/customers/{me['id']}/start-order", json={}, headers=headers))
    return ok(client.get("/orders/", params={"customer_id": me["id"]}, headers=headers))[0]


def stock(client, admin, item):
    now = ok(client.get(f"/products/{item['id']}", headers=admin))
    return now["stock_on_hand"], now["stock_reserved"]


def test_an_order_reserves_stock_and_adds_up(client, admin_headers, role_headers):
    mine, item = role_headers("customer"), product(client, admin_headers)
    cart = order(client, mine)
    refused(client.post(f"/orders/{cart['id']}/pay", json={}, headers=mine), "empty")
    ok(client.post(f"/products/{item['id']}/add-to-order", json={"order_id": cart["id"], "quantity": 4}, headers=mine))
    assert stock(client, admin_headers, item) == (6, 4)
    refused(client.post(f"/products/{item['id']}/add-to-order", json={"order_id": cart["id"], "quantity": 7}, headers=mine), "too little stock")
    assert stock(client, admin_headers, item) == (6, 4)  # a refused step changes nothing
    assert ok(client.get(f"/orders/{cart['id']}", headers=mine))["total"] == 20


def test_shipping_books_the_stock_out(client, admin_headers, role_headers):
    mine, staff, item = role_headers("customer"), role_headers("staff"), product(client, admin_headers)
    cart = order(client, mine)
    ok(client.post(f"/products/{item['id']}/add-to-order", json={"order_id": cart["id"], "quantity": 4}, headers=mine))
    assert client.post(f"/orders/{cart['id']}/ship", json={}, headers=staff).status_code == 409  # not paid
    ok(client.post(f"/orders/{cart['id']}/pay", json={}, headers=mine))
    refused(client.post(f"/products/{item['id']}/add-to-order", json={"order_id": cart["id"], "quantity": 1}, headers=mine), "not open")
    ok(client.post(f"/orders/{cart['id']}/ship", json={}, headers=staff))
    assert stock(client, admin_headers, item) == (6, 0)
    moved = ok(client.get("/stock_movements/", params={"product_id": item["id"]}, headers=mine))
    assert [(m["kind"], m["quantity"]) for m in moved] == [("shipped", 4)]
    assert client.post(f"/orders/{cart['id']}/cancel", json={}, headers=mine).status_code == 409  # too late


def test_cancelling_puts_everything_back(client, admin_headers, role_headers):
    mine, first, second = role_headers("customer"), product(client, admin_headers), product(client, admin_headers, stock=3)
    cart = order(client, mine)
    for item, n in ((first, 2), (second, 3)):
        ok(client.post(f"/products/{item['id']}/add-to-order", json={"order_id": cart["id"], "quantity": n}, headers=mine))
    ok(client.post(f"/orders/{cart['id']}/cancel", json={}, headers=mine))
    assert stock(client, admin_headers, first) == (10, 0) and stock(client, admin_headers, second) == (3, 0)


def test_nobody_fills_someone_elses_order(client, admin_headers, role_headers, login):
    cart, item = order(client, role_headers("customer")), product(client, admin_headers)
    other = login(client, f"{unique()}@example.com")
    assert client.get(f"/orders/{cart['id']}", headers=other).status_code == 404
    assert client.post(f"/products/{item['id']}/add-to-order", json={"order_id": cart["id"], "quantity": 1}, headers=other).status_code == 409
    assert stock(client, admin_headers, item) == (10, 0)
