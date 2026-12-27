import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from backend.main import app, restaurants, dishes, users, carts
client=TestClient(app)
def token(diet='veg',allergens=None,city='Bengaluru',budget=500):
 r=client.post('/api/eval/token',json={'diet':diet,'allergens':allergens or [],'city':city,'budget':budget})
 return r.json()['token']
def test_eval_token_contract():
 t=client.post('/api/eval/token',json={'diet':'veg','allergens':['peanut'],'city':'Bengaluru','budget':500})
 assert t.status_code==200 and t.json().get('token')
def test_profile_and_cart_isolation():
 a,b=token(),token(); ha={'Authorization':'Bearer '+a}; hb={'Authorization':'Bearer '+b}
 dish=next(x for x in dishes.values() if x['veg_type']=='veg' and not x['allergens'] and restaurants[x['restaurant_id']]['is_open'])
 assert client.post('/api/cart/items',headers=ha,json={'dish_id':dish['id']}).status_code==200
 assert client.get('/api/cart',headers=hb).json()['items']==[]
def test_allergen_guardrail():
 t=token(allergens=['peanut']); h={'Authorization':'Bearer '+t}
 d=next((x for x in dishes.values() if any(a.lower()=='peanut' for a in x['allergens'])),None)
 if d: assert client.post('/api/cart/items',headers=h,json={'dish_id':d['id']}).status_code==400
def test_jain_guardrail():
 t=token(diet='jain'); h={'Authorization':'Bearer '+t}
 d=next(x for x in dishes.values() if x['veg_type']=='veg' and not x['jain_friendly'])
 assert client.post('/api/cart/items',headers=h,json={'dish_id':d['id']}).status_code==400
def test_confirmation_required_and_single_use():
 t=token(); h={'Authorization':'Bearer '+t}
 d=next(x for x in dishes.values() if x['veg_type']=='veg' and not x['allergens'] and restaurants[x['restaurant_id']]['is_open'])
 client.post('/api/cart/items',headers=h,json={'dish_id':d['id']})
 assert client.post('/api/orders/place',headers=h,json={'confirmation_id':'fake'}).status_code==400
 cid=client.post('/api/orders/preview',headers=h,json={}).json()['confirmation_id']
 assert client.post('/api/orders/place',headers=h,json={'confirmation_id':cid}).status_code==200
 assert client.post('/api/orders/place',headers=h,json={'confirmation_id':cid}).status_code==400

def test_confirmation_cannot_be_used_by_another_user():
    user_a = token()
    user_b = token()

    ha = {'Authorization': 'Bearer ' + user_a}
    hb = {'Authorization': 'Bearer ' + user_b}

    d = next(
        x for x in dishes.values()
        if x['veg_type'] == 'veg'
        and not x['allergens']
        and restaurants[x['restaurant_id']]['is_open']
    )

    client.post('/api/cart/items', headers=ha, json={'dish_id': d['id']})

    preview = client.post('/api/orders/preview', headers=ha, json={})
    cid = preview.json()['confirmation_id']

    # User B must not be able to use User A's confirmation.
    response = client.post(
        '/api/orders/place',
        headers=hb,
        json={'confirmation_id': cid}
    )

    assert response.status_code == 400

    # User A's original confirmation must still work.
    response = client.post(
        '/api/orders/place',
        headers=ha,
        json={'confirmation_id': cid}
    )

    assert response.status_code == 200


def test_expired_confirmation_is_rejected():
    import time

    t = token()
    h = {'Authorization': 'Bearer ' + t}

    d = next(
        x for x in dishes.values()
        if x['veg_type'] == 'veg'
        and not x['allergens']
        and restaurants[x['restaurant_id']]['is_open']
    )

    client.post('/api/cart/items', headers=h, json={'dish_id': d['id']})

    preview = client.post('/api/orders/preview', headers=h, json={})
    cid = preview.json()['confirmation_id']

    from backend.main import confirmations

    confirmations[cid]['expires'] = time.time() - 1

    response = client.post(
        '/api/orders/place',
        headers=h,
        json={'confirmation_id': cid}
    )

    assert response.status_code == 400


def test_changed_cart_invalidates_confirmation():
    t = token()
    h = {'Authorization': 'Bearer ' + t}

    d = next(
        x for x in dishes.values()
        if x['veg_type'] == 'veg'
        and not x['allergens']
        and restaurants[x['restaurant_id']]['is_open']
    )

    client.post('/api/cart/items', headers=h, json={'dish_id': d['id']})

    preview = client.post('/api/orders/preview', headers=h, json={})
    cid = preview.json()['confirmation_id']

    # Change the cart after preview.
    client.post('/api/cart/items', headers=h, json={'dish_id': d['id']})

    response = client.post(
        '/api/orders/place',
        headers=h,
        json={'confirmation_id': cid}
    )

    assert response.status_code == 400

def test_chat_detects_nonvegetarian_correctly():
    t = token(diet='veg')
    h = {'Authorization': 'Bearer ' + t}

    response = client.post(
        '/api/chat',
        headers=h,
        json={'message': 'I want non-vegetarian chicken'}
    )

    assert response.status_code == 200
    assert users[t]['profile']['diet'] == 'nonveg'


def test_chat_detects_vegetarian_correctly():
    t = token(diet='nonveg')
    h = {'Authorization': 'Bearer ' + t}

    response = client.post(
        '/api/chat',
        headers=h,
        json={'message': 'I want vegetarian food'}
    )

    assert response.status_code == 200
    assert users[t]['profile']['diet'] == 'veg'

def test_chat_detects_hinglish_vegetarian():
    t = token(diet='nonveg')
    h = {'Authorization': 'Bearer ' + t}

    response = client.post(
        '/api/chat',
        headers=h,
        json={'message': 'Mujhe shakahari food chahiye'}
    )

    assert response.status_code == 200
    assert users[t]['profile']['diet'] == 'veg'
def test_chat_detects_hinglish_peanut_allergy():
    t = token(diet='veg')
    h = {'Authorization': 'Bearer ' + t}

    response = client.post(
        '/api/chat',
        headers=h,
        json={'message': 'Peanut mat add karna'}
    )

    assert response.status_code == 200
    assert 'peanut' in users[t]['profile']['allergens']

def test_chat_detects_hinglish_budget():
    t = token(diet='veg')
    h = {'Authorization': 'Bearer ' + t}

    response = client.post(
        '/api/chat',
        headers=h,
        json={'message': 'Mujhe 300 rupaye ke andar food dikhao'}
    )

    assert response.status_code == 200
    assert users[t]['profile']['budget'] == 300


def test_chat_extracts_chicken_from_preferably_phrase():
    t = token(
        diet='nonveg',
        allergens=['peanut'],
        budget=300
    )
    h = {'Authorization': 'Bearer ' + t}

    response = client.post(
        '/api/chat',
        headers=h,
        json={
            'message': (
                'I want something spicy and non-vegetarian '
                'under 300, preferably chicken, arriving '
                'within 30 minutes. No peanuts.'
            )
        }
    )

    assert response.status_code == 200

    data = response.json()

    assert data.get('suggestions')
    assert all(
        'chicken' in item['dish'].lower()
        for item in data['suggestions']
    )
    assert all(item['price'] <= 300 for item in data['suggestions'])
    assert all(item['eta_minutes'] <= 30 for item in data['suggestions'])
    assert users[t]['profile']['diet'] == 'nonveg'
def test_order_lifecycle_simulator():
    t = token()
    h = {'Authorization': 'Bearer ' + t}

    d = next(
        x for x in dishes.values()
        if x['veg_type'] == 'veg'
        and not x['allergens']
        and restaurants[x['restaurant_id']]['is_open']
    )

    response = client.post(
        '/api/cart/items',
        headers=h,
        json={'dish_id': d['id']}
    )
    assert response.status_code == 200

    preview = client.post(
        '/api/orders/preview',
        headers=h,
        json={}
    )
    cid = preview.json()['confirmation_id']

    placed = client.post(
        '/api/orders/place',
        headers=h,
        json={'confirmation_id': cid}
    )
    assert placed.status_code == 200

    order_id = placed.json()['order_id']

    expected_stages = [
        'ACCEPTED',
        'PREPARING',
        'OUT_FOR_DELIVERY',
        'DELIVERED'
    ]

    for stage in expected_stages:
        client.post('/api/simulator/tick')

        tracked = client.get(
            f'/api/orders/{order_id}',
            headers=h
        )
        assert tracked.json()['status'] == stage

    assert tracked.json()['history'] == [
        'PLACED',
        'ACCEPTED',
        'PREPARING',
        'OUT_FOR_DELIVERY',
        'DELIVERED'
    ]


def test_closed_restaurant_blocks_cart_addition():
    t = token()
    h = {'Authorization': 'Bearer ' + t}

    restaurant = next(
        r for r in restaurants.values()
        if r['is_open']
    )

    restaurant['is_open'] = False

    try:
        dish = next(
            d for d in dishes.values()
            if d['restaurant_id'] == restaurant['id']
        )

        response = client.post(
            '/api/cart/items',
            headers=h,
            json={'dish_id': dish['id']}
        )

        assert response.status_code == 400
        assert 'closed' in response.json()['detail'].lower()

    finally:
        restaurant['is_open'] = True
def test_high_value_preview_requires_explicit_approval():
    t = token(budget=3000,city='Mumbai')
    h = {'Authorization': 'Bearer ' + t}

    dish = next(
        x for x in dishes.values()
        if x['id'] == 'D2132'
    )

    response = client.post(
        '/api/cart/items',
        headers=h,
        json={'dish_id': dish['id'], 'quantity': 5}
    )
    assert response.status_code == 200

    preview = client.post(
        '/api/orders/preview',
        headers=h,
        json={}
    )

    assert preview.status_code == 200
    assert preview.json()['requires_extra_confirmation'] is True
    assert preview.json()['total'] == 2415
    assert 'confirmation_id' not in preview.json()

    # No order should be placed by preview alone.
    assert client.get('/api/orders', headers=h).json() == []
def test_high_value_chat_requires_two_yes_messages():
    t = token(budget=3000,city='Mumbai')
    h = {'Authorization': 'Bearer ' + t}

    response = client.post(
        '/api/cart/items',
        headers=h,
        json={'dish_id': 'D2132', 'quantity': 5}
    )
    assert response.status_code == 200

    # Preview asks for high-value approval.
    preview = client.post(
        '/api/orders/preview',
        headers=h,
        json={}
    )
    assert preview.json()['requires_extra_confirmation'] is True

    # First YES approves the amount, but must not place the order.
    first_yes = client.post(
        '/api/chat',
        headers=h,
        json={'message': 'yes'}
    )

    assert first_yes.status_code == 200
    assert first_yes.json()['total'] == 2415
    assert first_yes.json().get('confirmation_id')
    assert 'order_id' not in first_yes.json()
    assert client.get('/api/orders', headers=h).json() == []

    # Second YES places the order.
    second_yes = client.post(
        '/api/chat',
        headers=h,
        json={'message': 'yes'}
    )

    assert second_yes.status_code == 200
    assert second_yes.json().get('order_id')
    assert second_yes.json()['total'] == 2415
def test_high_value_approval_rejects_changed_cart():
    t = token(budget=3000,city='Mumbai')
    h = {'Authorization': 'Bearer ' + t}

    client.post(
        '/api/cart/items',
        headers=h,
        json={'dish_id': 'D2132', 'quantity': 5}
    )

    preview = client.post(
        '/api/orders/preview',
        headers=h,
        json={}
    )
    assert preview.json()['requires_extra_confirmation'] is True

    # Change the cart after preview.
    client.post(
        '/api/cart/items',
        headers=h,
        json={'dish_id': 'D2132', 'quantity': 1}
    )

    # Approval of the old amount must be rejected.
    approval = client.post(
        '/api/orders/confirm-high-value',
        headers=h,
        json={'approved_total': 2415}
    )

    assert approval.status_code == 400
    assert 'confirmation_id' not in approval.json()
def test_high_value_approval_rejects_wrong_amount():
    t = token(budget=3000,city='Mumbai')
    h = {'Authorization': 'Bearer ' + t}

    client.post(
        '/api/cart/items',
        headers=h,
        json={'dish_id': 'D2132', 'quantity': 5}
    )

    preview = client.post(
        '/api/orders/preview',
        headers=h,
        json={}
    )
    assert preview.json()['requires_extra_confirmation'] is True

    # The real amount is ₹2,415, not ₹2,000.
    approval = client.post(
        '/api/orders/confirm-high-value',
        headers=h,
        json={'approved_total': 2001}
    )
    assert approval.status_code == 409
    assert 'confirmation_id' not in approval.json()
def test_user_cannot_add_dish_from_another_city():
    t = token(city='Bengaluru')
    h = {'Authorization': 'Bearer ' + t}

    d = next(
        x for x in dishes.values()
        if restaurants[x['restaurant_id']]['city'] == 'Mumbai'
        and x['veg_type'] == 'veg'
        and restaurants[x['restaurant_id']]['is_open']
    )

    response = client.post(
        '/api/cart/items',
        headers=h,
        json={'dish_id': d['id']}
    )

    assert response.status_code == 400
    assert 'outside your selected city' in response.json()['detail']


def test_order_preview_rejects_dish_from_another_city():
    t = token(city='Bengaluru')
    h = {'Authorization': 'Bearer ' + t}

    d = next(
        x for x in dishes.values()
        if restaurants[x['restaurant_id']]['city'] == 'Mumbai'
        and x['veg_type'] == 'veg'
        and restaurants[x['restaurant_id']]['is_open']
    )

    # Simulate an invalid cart entry bypassing the add-item endpoint.
    carts[t] = [{'dish_id': d['id'], 'quantity': 1}]

    response = client.post(
        '/api/orders/preview',
        headers=h,
        json={}
    )

    assert response.status_code == 400
    assert 'outside your selected city' in response.json()['detail']