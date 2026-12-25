import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from backend.main import app, restaurants, dishes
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

    assert response.status_code == 409
