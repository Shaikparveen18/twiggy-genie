"""Twiggy Genie commerce API + MCP server. Dataset-backed demo implementation."""
from __future__ import annotations
import json, os, math, secrets, time, asyncio, re
from pathlib import Path
from datetime import datetime, timezone
from typing import Optional, Literal
from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT=Path(__file__).resolve().parent.parent
DATA=ROOT/'dataset'/'1797832421911-twiggy_genie_v1'/'twiggy_genie_v1'
restaurants={x['id']:x for x in json.loads((DATA/'restaurants.json').read_text())}
dishes={x['id']:x for x in json.loads((DATA/'dishes.json').read_text())}
by_rest={rid:[] for rid in restaurants}
for d in dishes.values(): by_rest[d['restaurant_id']].append(d)
users={}; carts={}; orders={}; confirmations={}
CITY_CENTRES={'Bengaluru':(12.9716,77.5946),'Mumbai':(19.076,72.8777),'Delhi':(28.6139,77.209),'Hyderabad':(17.385,78.4867),'Chennai':(13.0827,80.2707),'Pune':(18.5204,73.8567)}
app=FastAPI(title='Twiggy Genie API',version='1.0.0')
app.add_middleware(CORSMiddleware,allow_origins=['*'],allow_credentials=True,allow_methods=['*'],allow_headers=['*'])

class Profile(BaseModel):
    diet: Literal['veg','jain','eggetarian','nonveg']='veg'
    allergens:list[str]=[]; city:str='Bengaluru'; budget:float=500
    address:str=''; lat:Optional[float]=None; lng:Optional[float]=None
class TokenRequest(Profile): pass
class SearchRequest(BaseModel): city:Optional[str]=None; cuisine:Optional[str]=None; veg:Optional[bool]=None; max_price:Optional[float]=None; min_rating:Optional[float]=None; max_eta:Optional[int]=None; query:Optional[str]=None
class AddRequest(BaseModel): dish_id:str; quantity:int=Field(1,ge=1,le=20)
class PreviewRequest(BaseModel):
    address:Optional[str]=None
class PlaceRequest(BaseModel):
    confirmation_id: str

class HighValueConsentRequest(BaseModel):
    approved_total: float = Field(..., gt=2000)

class ChatRequest(BaseModel):
    message: str

def auth(authorization:Optional[str]=Header(None)):
    token=(authorization or '').removeprefix('Bearer ').strip()
    if not token or token not in users: raise HTTPException(401,'Valid bearer token required')
    return token

def safe_dish(d, profile):
    diet=profile['diet']; vt=d['veg_type']
    if diet in ('veg','jain') and vt!='veg': return False
    if diet=='eggetarian' and vt=='nonveg': return False
    if diet=='jain' and not d.get('jain_friendly',False): return False
    blocked={a.lower() for a in profile.get('allergens',[])}
    if blocked.intersection(a.lower() for a in d.get('allergens',[])): return False
    return True

def eta_for(r, d, profile):
    lat=profile.get('lat'); lng=profile.get('lng')
    if lat is None or lng is None: lat,lng=CITY_CENTRES.get(profile['city'],CITY_CENTRES['Bengaluru'])
    # Haversine + conservative city average 20 km/h
    R=6371; p1=math.radians(lat); p2=math.radians(r['lat']); dp=math.radians(r['lat']-lat); dl=math.radians(r['lng']-lng)
    a=math.sin(dp/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    km=2*R*math.asin(math.sqrt(a)); travel=max(5,math.ceil(km/20*60))
    return int(d['prep_minutes'])+travel

def cart_for(uid): return carts.setdefault(uid,[])
def invalidate_order_approvals(uid):
    # Invalidate the normal order confirmation.
    old_confirmation = users[uid].pop('pending_confirmation', None)

    if old_confirmation:
        confirmations.pop(old_confirmation, None)

    # Invalidate any pending high-value approval.
    users[uid].pop('pending_high_value', None)
def cart_view(uid):
    items=[]; total=0
    for line in cart_for(uid):
        d=dishes[line['dish_id']]; r=restaurants[d['restaurant_id']]; sub=d['price']*line['quantity']; total+=sub
        items.append({'dish_id':d['id'],'name':d['name'],'restaurant_id':r['id'],'restaurant':r['name'],'quantity':line['quantity'],'unit_price':d['price'],'subtotal':sub,'veg_type':d['veg_type'],'spice_level':d['spice_level']})
    return {'items':items,'total':total,'item_count':sum(x['quantity'] for x in cart_for(uid))}

def validate_cart(uid):
    profile=users[uid]['profile']; lines=cart_for(uid)
    if not lines: raise HTTPException(400,'Cart is empty')
    total=0; eta=0
    for line in lines:
        d=dishes.get(line['dish_id'])
        if not d or not safe_dish(d,profile): raise HTTPException(400,'Cart violates diet or allergen profile')
        r=restaurants[d['restaurant_id']]
        if r['city'].lower() != profile['city'].lower():
            raise HTTPException(400, 'Restaurant is outside your selected city')
        if not r['is_open']:
            raise HTTPException(400,f"{r['name']} is closed")
        total+=d['price']*line['quantity']; eta=max(eta,eta_for(r,d,profile))
    return total,eta

@app.get('/')
def home(): return {'name':'Twiggy Genie','status':'ok','restaurants':len(restaurants),'dishes':len(dishes)}
@app.post('/api/eval/token')
def eval_token(p:TokenRequest):
    if p.city not in CITY_CENTRES: raise HTTPException(400,'Unsupported city')
    token=secrets.token_urlsafe(32); users[token]={'profile':p.model_dump(),'created_at':time.time()}; carts[token]=[]
    return {'token':token}
@app.post('/api/auth/signup')
def signup(p:TokenRequest): return eval_token(p)
@app.post('/api/auth/login')
def login(authorization:Optional[str]=Header(None)):
    if authorization and authorization.startswith('Bearer ') and authorization[7:] in users: return {'token':authorization[7:]}
    raise HTTPException(401,'Use your existing bearer token')
@app.get('/api/profile')
def profile(uid:str=Depends(auth)): return users[uid]['profile']
@app.put('/api/profile')
def update_profile(p:Profile,uid:str=Depends(auth)):
    users[uid]['profile']=p.model_dump(); return p.model_dump()
@app.get('/restaurants')
def list_restaurants(city:Optional[str]=None,uid:str=Depends(auth)):
    city=city or users[uid]['profile']['city']; return [r for r in restaurants.values() if r['city'].lower()==city.lower()]
@app.get('/restaurants/{restaurant_id}')
def restaurant_detail(restaurant_id:str,uid:str=Depends(auth)):
    if restaurant_id not in restaurants: raise HTTPException(404,'Restaurant not found')
    return restaurants[restaurant_id]
@app.get('/restaurants/{restaurant_id}/menu')
def menu(restaurant_id:str,uid:str=Depends(auth)):
    if restaurant_id not in restaurants: raise HTTPException(404,'Restaurant not found')
    return {'restaurant':restaurants[restaurant_id],'dishes':by_rest[restaurant_id]}
@app.get('/dishes')
def list_dishes(uid:str=Depends(auth)): return list(dishes.values())

@app.post('/api/search')
def search(q: SearchRequest, uid: str = Depends(auth)):
    p = users[uid]['profile']
    city = q.city or p['city']
    out = []

    for d in dishes.values():
        r = restaurants[d['restaurant_id']]

        if r['city'].lower() != city.lower():
            continue

        if not r['is_open'] or not safe_dish(d, p):
            continue

        if q.cuisine and q.cuisine.lower() not in r['cuisine'].lower():
            continue

        if q.veg is True and d['veg_type'] != 'veg':
            continue

        if q.veg is False and d['veg_type'] == 'veg':
            continue

        if q.max_price is not None and d['price'] > q.max_price:
            continue

        if q.min_rating is not None and d['rating'] < q.min_rating:
            continue

        # Food keyword must match the dish name only.
        # Do not match restaurant names or cuisine names here.
        if q.query and q.query.lower() not in d['name'].lower():
            continue

        eta = eta_for(r, d, p)

        if q.max_eta is not None and eta > q.max_eta:
            continue

        out.append({
            'dish': d,
            'restaurant': r,
            'eta_minutes': eta
        })

    return sorted(
        out,
        key=lambda x: (
            x['eta_minutes'],
            x['dish']['price'],
            -x['dish']['rating']
        )
    )[:100]

@app.post('/api/cart/items')
def add_item(a:AddRequest,uid:str=Depends(auth)):
    d=dishes.get(a.dish_id)
    if not d: raise HTTPException(404,'Dish not found')
    p=users[uid]['profile']; r=restaurants[d['restaurant_id']]
    if r['city'].lower() != p['city'].lower():
        raise HTTPException(400, 'Restaurant is outside your selected city')
    if not safe_dish(d,p):
        raise HTTPException(400,'Blocked: dish conflicts with diet or allergen profile')
    if not r['is_open']:
        raise HTTPException(400,'Restaurant is closed')

    line=next((x for x in cart_for(uid) if x['dish_id']==a.dish_id),None)
    if line: line['quantity']+=a.quantity
    else: cart_for(uid).append({'dish_id':a.dish_id,'quantity':a.quantity})

    invalidate_order_approvals(uid)

    return cart_view(uid)
@app.get('/api/cart')
def view_cart(uid:str=Depends(auth)): return cart_view(uid)

@app.delete('/api/cart/items/{dish_id}')
def remove_cart_item(dish_id: str, uid: str = Depends(auth)):
    line = next(
        (x for x in cart_for(uid) if x['dish_id'] == dish_id),
        None
    )

    if not line:
        raise HTTPException(404, 'Dish not found in cart')

    carts[uid] = [
        x for x in cart_for(uid)
        if x['dish_id'] != dish_id
    ]

    invalidate_order_approvals(uid)

    return {
        'message': 'Item removed successfully',
        'cart': cart_view(uid)
    }

@app.delete('/api/cart')
def clear_cart(uid: str = Depends(auth)):
    carts[uid] = []
    invalidate_order_approvals(uid)
    return cart_view(uid)
@app.patch('/api/cart/items/{dish_id}')
def update_cart_quantity(
    dish_id: str,
    quantity: int,
    uid: str = Depends(auth)
):
    line = next(
        (x for x in cart_for(uid) if x['dish_id'] == dish_id),
        None
    )

    if not line:
        raise HTTPException(404, 'Dish not found in cart')

    if quantity < 0:
        raise HTTPException(400, 'Quantity cannot be negative')

    # Quantity zero removes the item.
    if quantity == 0:
        carts[uid] = [
            x for x in cart_for(uid)
            if x['dish_id'] != dish_id
        ]
    else:
        line['quantity'] = quantity

    # Cancel an old preview because the cart changed.
    invalidate_order_approvals(uid)

    return cart_view(uid)
@app.post('/api/orders/preview')
def preview_order(a: PreviewRequest, uid: str = Depends(auth)):
    total, eta = validate_cart(uid)

    # Invalidate any previous confirmation.
    old_confirmation = users[uid].pop('pending_confirmation', None)
    if old_confirmation:
        confirmations.pop(old_confirmation, None)

    # High-value orders require separate approval.
    if total > 2000:
        users[uid]['pending_high_value'] = {
            'total': total,
            'cart': [x.copy() for x in cart_for(uid)],
            'address': a.address or users[uid]['profile'].get('address', '')
        }

        return {
            'requires_extra_confirmation': True,
            'total': total,
            'message': (
                f'Your cart is ₹{total}, above ₹2,000. '
                f'Reply YES to approve this exact amount before proceeding.'
            )
        }

    # A normal preview cancels any previous high-value approval request.
    users[uid].pop('pending_high_value', None)

    cid = secrets.token_urlsafe(24)

    confirmations[cid] = {
        'user': uid,
        'expires': time.time() + 300,
        'total': total,
        'address': a.address or users[uid]['profile'].get('address', ''),
        'cart': [x.copy() for x in cart_for(uid)]
    }

    users[uid]['pending_confirmation'] = cid

    return {
        'confirmation_id': cid,
        'expires_in_seconds': 300,
        'total': total,
        'eta_minutes': eta,
        'items': cart_view(uid)['items'],
        'message': 'Review the cart and say yes to place this order.'
    }
@app.post('/api/orders/confirm-high-value')
def confirm_high_value_order(
    a: HighValueConsentRequest,
    uid: str = Depends(auth)
):
    pending = users[uid].get('pending_high_value')

    if not pending:
        raise HTTPException(
            400,
            'No high-value order is waiting for approval. Preview again.'
        )

    # Recheck that the cart has not changed.
    if cart_for(uid) != pending['cart']:
        users[uid].pop('pending_high_value', None)
        raise HTTPException(
            409,
            'Cart changed after the high-value preview. Preview again.'
        )

    # Revalidate the cart and its current total.
    total, eta = validate_cart(uid)

    if total != pending['total'] or a.approved_total != pending['total']:
        users[uid].pop('pending_high_value', None)
        raise HTTPException(
            409,
            'Approved amount does not match the current cart. Preview again.'
        )

    # Create the normal five-minute confirmation.
    cid = secrets.token_urlsafe(24)

    confirmations[cid] = {
        'user': uid,
        'expires': time.time() + 300,
        'total': total,
        'address': pending['address'],
        'cart': [x.copy() for x in cart_for(uid)]
    }

    users[uid].pop('pending_high_value', None)
    users[uid]['pending_confirmation'] = cid

    return {
        'confirmation_id': cid,
        'expires_in_seconds': 300,
        'total': total,
        'eta_minutes': eta,
        'items': cart_view(uid)['items'],
        'message': (
            'High-value amount approved. Review the order and say YES '
            'again to place it.'
        )
    }
@app.post('/api/orders/place')
def place_order_api(a: PlaceRequest, uid: str = Depends(auth)):
    c = confirmations.get(a.confirmation_id)

    # Check that the confirmation exists and belongs to this user.
    if not c or c['user'] != uid:
        raise HTTPException(
            400,
            'Missing, invalid, expired, or already-used confirmation id. Preview again.'
        )

    # Check expiry.
    if c['expires'] < time.time():
        confirmations.pop(a.confirmation_id, None)
        raise HTTPException(
            400,
            'Missing, invalid, expired, or already-used confirmation id. Preview again.'
        )

    # Consume the confirmation only after ownership and expiry checks.
    confirmations.pop(a.confirmation_id, None)

    # Check that the cart has not changed.
    if cart_for(uid) != c['cart']:
        raise HTTPException(
            409,
            'Cart changed after preview. Preview again.'
        )

    # Revalidate dietary restrictions and restaurant availability.
    total, eta = validate_cart(uid)

    oid = 'TW' + secrets.token_hex(5).upper()

    orders[oid] = {
        'order_id': oid,
        'user': uid,
        'status': 'PLACED',
        'items': cart_view(uid)['items'],
        'total': total,
        'eta_minutes': eta,
        'address': c['address'],
        'created_at': datetime.now(timezone.utc).isoformat(),
        'history': ['PLACED']
    }

    carts[uid] = []

    return {
        k: v for k, v in orders[oid].items() if k != 'user'
    }

@app.get('/api/orders')
def my_orders(uid:str=Depends(auth)): return [{k:v for k,v in o.items() if k!='user'} for o in orders.values() if o['user']==uid]
@app.get('/api/orders/{order_id}')
def track_order_api(order_id:str,uid:str=Depends(auth)):
    o=orders.get(order_id)
    if not o or o['user']!=uid: raise HTTPException(404,'Order not found')
    return {k:v for k,v in o.items() if k!='user'}
@app.post('/api/orders/{order_id}/cancel')
def cancel_order_api(order_id:str,uid:str=Depends(auth)):
    o=orders.get(order_id)
    if not o or o['user']!=uid: raise HTTPException(404,'Order not found')
    if o['status'] not in ('PLACED','ACCEPTED'): raise HTTPException(400,'Order can no longer be cancelled')
    o['status']='CANCELLED'; o['history'].append('CANCELLED'); return {'order_id':order_id,'status':o['status']}
@app.post('/api/simulator/tick')
def simulator_tick():
    stages=['PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY','DELIVERED']; changed=[]
    for o in orders.values():
        if o['status'] in stages[:-1]:
            o['status']=stages[stages.index(o['status'])+1]; o['history'].append(o['status']); changed.append({'order_id':o['order_id'],'status':o['status']})
    return {'updated':changed}

# Simple deterministic Genie chat: constrained search and cart editing; no external LLM required.

# Simple deterministic Genie chat: constrained search and cart editing.
@app.post('/api/chat')

def chat(c: ChatRequest, uid: str = Depends(auth)):
    msg = c.message.lower()

    # Hinglish support: normalize common Hindi phrases.
    hinglish_phrases = [
        ("peanut mat add karna", "no peanut"),
        ("moongfali mat add karna", "no peanut"),
        ("peanuts mat daalna", "no peanuts"),
        ("peanut mat daalna", "no peanut"),
        ("bina moongfali", "no peanut"),
        ("bina peanuts", "no peanuts"),
        ("bina peanut", "no peanut"),
        ("sabse jaldi", "fastest"),
        ("kam teekha", "less spicy"),
        ("kam tikha", "less spicy"),
        ("zyada teekha", "spicy"),
        ("bahut teekha", "spicy"),
        ("ke andar", "under"),
        ("rupaye", ""),
        ("rupees", ""),
        ("mujhe", ""),
        ("chahiye", ""),
        ("kuch", ""),
        ("dikhao", "show"),
        ("batao", "show"),
        ("order karo", "order"),
        ("kar do", ""),
        ("jaldi", "fast"),
        ("sasta", "cheap"),
        ("mehenga", "expensive"),
        ("shakahari", "vegetarian"),
        ("anda wala", "eggetarian"),
        ("non veg", "nonveg"),
        ("mat daalna", "no"),
    ]

    for hindi, english in hinglish_phrases:
        msg = msg.replace(hindi, english)

# Convert "300 under" into "under 300".
    msg = re.sub(
    r'₹?\s*(\d{1,5})\s+under\b',
    r'under \1',
    msg
)
    p = users[uid]['profile']
    # 1. Handle a dish selected from a frontend suggestion card.
    selected = re.search(r'\b(?:choose|add)\s+(D\d+)\b', msg, re.I)

    if selected:
        did = selected.group(1).upper()
        d = dishes.get(did)

        if not d:
            return {'reply': 'Sorry, I could not find that dish.'}

        if not safe_dish(d, p):
            return {
                'reply': 'This dish does not match your dietary or allergen profile.'
            }

        r = restaurants[d['restaurant_id']]

        if not r['is_open']:
            return {'reply': f"{r['name']} is currently closed."}

        if d['price'] > p.get('budget', 500):
            return {'reply': 'This dish exceeds your profile budget.'}

        add_item(AddRequest(dish_id=did), uid)
        users[uid]['last_dish_id'] = did

        return {
            'reply': f"Added {d['name']} from {r['name']} to your cart.",
            'cart': cart_view(uid),
            'tool_calls': ['add_to_cart', 'view_cart']
        }

    # 2. Confirm an order only after an order preview.
        # 2. First YES: approve the exact high-value amount.
    affirmative = re.search(
        r'\b(?:yes|yeah|yep|confirm|place order)\b',
        msg
    )

    if affirmative and users[uid].get('pending_high_value'):
        pending = users[uid]['pending_high_value']

        result = confirm_high_value_order(
            HighValueConsentRequest(
                approved_total=pending['total']
            ),
            uid
        )

        return {
            **result,
            'reply': result['message'],
            'tool_calls': ['confirm_high_value_order', 'preview_order']
        }

    # 3. Second YES: place the order after normal preview confirmation.
    if affirmative and users[uid].get('pending_confirmation'):
        cid = users[uid].pop('pending_confirmation')

        return place_order_api(
            PlaceRequest(confirmation_id=cid),
            uid
        )

    # 3. Change the last selected dish quantity to two.
    if any(x in msg for x in (
        'make it two',
        'make that two',
        'change it to two',
        'double it'
    )) and users[uid].get('last_dish_id'):

        did = users[uid]['last_dish_id']

        line = next(
            (x for x in cart_for(uid) if x['dish_id'] == did),
            None
        )

        if line:
            line['quantity'] = 2
            invalidate_order_approvals(uid)

        return {
            'reply': 'Done - I changed the last selected dish to quantity 2. Please review your cart.',
            'cart': cart_view(uid),
            'tool_calls': ['view_cart']
        }

    # 4. Show the current cart.
    if 'cart' in msg and any(w in msg for w in ('show', 'view', 'what')):
        return {
            'reply': 'Here is your current cart.',
            'cart': cart_view(uid),
            'tool_calls': ['view_cart']
        }

    
    # 5. Remove one selected dish or clear the cart.

    remove_match = re.search(
        r'\bremove\s+(D\d+)\b',
        msg,
        re.I
    )

    if remove_match:
        did = remove_match.group(1).upper()

        result = remove_cart_item(did, uid)

        return {
            'reply': 'The selected item has been removed from your cart.',
            'cart': result['cart'],
            'tool_calls': ['remove_cart_item', 'view_cart']
        }

    if 'clear cart' in msg:
        carts[uid] = []
        invalidate_order_approvals(uid)

        return {
            'reply': 'I cleared your cart.',
            'cart': cart_view(uid),
            'tool_calls': ['clear_cart']
        }


    # 6. Check whether the user has selected a city.
    
    # 6. Check whether the user has selected a city.
    if not p.get('city'):
        return {'reply': 'Which city should I search in?'}

    # 7. Read and update dietary preference.
    if re.search(r'\b(jain)\b', msg):
        p['diet'] = 'jain'
    elif re.search(r'\b(non[- ]?vegetarian|nonveg)\b', msg):
        p['diet'] = 'nonveg'
    elif re.search(r'\b(eggetarian)\b', msg):
        p['diet'] = 'eggetarian'
    elif re.search(r'\b(vegetarian|veg)\b', msg):
        p['diet'] = 'veg'

    # 8. Read and update allergen restrictions.
    allergen_words = {
        'peanuts': 'peanut',
        'peanut': 'peanut',
        'dairy': 'dairy',
        'milk': 'dairy',
        'egg': 'egg',
        'eggs': 'egg',
        'gluten': 'gluten',
        'wheat': 'gluten',
        'shellfish': 'shellfish',
        'soy': 'soy',
        'soya': 'soy',
        'tree nuts': 'tree_nut',
        'tree nut': 'tree_nut'
    }

    for phrase, allergen in allergen_words.items():
        if re.search(r'\bno\s+' + re.escape(phrase) + r'\b', msg):
            if allergen not in p.setdefault('allergens', []):
                p['allergens'].append(allergen)

    # 9. Read budget.
    budget = p.get('budget', 500)

    m = re.search(
        r'(?:under|below|within|less than|up to)\s*(?:₹|rs\.?\s*)?(\d{1,5})',
        msg,
        re.I
    )

    if m:
        budget = float(m.group(1))
        p['budget'] = budget

    # 10. Read delivery-time constraint.
    max_eta = None

    mt = re.search(r'(\d+)\s*(?:min|minutes)\b', msg, re.I)

    if mt:
        max_eta = int(mt.group(1))

    # 11. Detect spice preference.
    spice = 5 if 'spicy' in msg and 'less spicy' not in msg else None

    # 12. Extract the actual food keyword.
    food_query = msg

    remove_patterns = [
        r'(?:under|below|within|less than|up to|max(?:imum)?|budget(?: of)?)\s*[^0-9]*\d+(?:\.\d+)?',
        r'\b\d+\s*(?:min|minutes)\b',
        r'\b(?:i am|i\'m|im|my diet is|i prefer|i prefer to eat)\s+(?:a\s+)?(?:vegetarian|veg|jain|eggetarian|non[- ]?vegetarian|nonveg)\b',
        r'\b(?:vegetarian|veg|jain|eggetarian|non[- ]?vegetarian|nonveg)\b',
        r'\bno\s+(?:peanuts?|milk|dairy|eggs?|gluten|wheat|shellfish|soy|soya|tree nuts?)\b',
        r'\b(?:arrives?|arriving|within|in)\b',
        r'\b(?:minutes?|mins?)\b',
        r'\b(?:i|me|want|would|like|to|order|find|search|show|give|suggest|recommend|please|some|any|food|dish|for|the|a|an|my|nearby|available|availability|is|are|was|were|on|at|do|does|there|dataset|menu|spicy|less|quickest|cheapest|price|lowest|fastest|something|that|anything)\b',
        r'\b(?:and|preferably)\b'
    ]

    for pattern in remove_patterns:
        food_query = re.sub(pattern, ' ', food_query, flags=re.I)

    food_query = re.sub(r'[^a-zA-Z0-9 ]', ' ', food_query)
    food_query = ' '.join(food_query.split()).strip()
    print("DEBUG FOOD QUERY:", repr(food_query))

    # 13. Search with the extracted keyword and constraints.
    q = SearchRequest(
        max_price=budget,
        max_eta=max_eta,
        query=food_query or None
    )

    candidates = search(q, uid)




    # 11. Handle a request to swap the previous dish.
    # 11. Handle a request to swap the previous dish.
    if 'swap' in msg and users[uid].get('last_dish_id'):

        old_id = users[uid]['last_dish_id']
        old = dishes.get(old_id)

        if old:
            candidates = [
                x for x in candidates
                if x['dish']['id'] != old_id
                and x['dish']['spice_level'] < old['spice_level']
        ]

            if not candidates:
                return {
                'reply': 'I could not find a less spicy replacement. Your existing cart is unchanged.',
                'cart': cart_view(uid),
                'tool_calls': ['search_restaurants', 'view_cart']
            }

        # Remove the old dish only after a replacement is found.
            carts[uid] = [
                line for line in cart_for(uid)
                if line['dish_id'] != old_id
            ]

            invalidate_order_approvals(uid)
    # 12. Apply spice filters.
    if spice:
        candidates = [
            x for x in candidates
            if x['dish']['spice_level'] >= 3
        ]

    if 'less spicy' in msg:
        candidates = [
            x for x in candidates
            if x['dish']['spice_level'] <= 2
        ]

    
    # 13. Handle no matching dishes.
    if not candidates:

        if food_query:
            reply = (
                f"Sorry! I couldn't find any {food_query} "
                f"matching your dietary preferences and budget "
                f"of ₹{budget:.0f} in {p['city']}. "
                "Would you like to increase your budget?"
            )
        else:
            reply = (
                "I could not find an open dish matching your "
                "profile and constraints. Would you like to "
                "relax the budget or delivery time?"
            )

        return {
            'reply': reply,
            'cart': cart_view(uid),
            'tool_calls': ['search_restaurants']
        }


    # 14. Ask the user to choose when multiple dishes match.
    if len(candidates) > 1 and not any(
        x in msg for x in (
            'choose',
            'first',
            'suggest one',
            'recommend one'
        )
    ):
        return {
            'reply': 'I found several safe matches. Do you prefer the quickest delivery or the lowest price?',
            'suggestions': [
                {
                    'dish_id': x['dish']['id'],
                    'dish': x['dish']['name'],
                    'restaurant': x['restaurant']['name'],
                    'price': x['dish']['price'],
                    'eta_minutes': x['eta_minutes']
                }
                for x in candidates[:5]
            ],
            'cart': cart_view(uid),
            'tool_calls': ['search_restaurants']
        }

    # 15. Add the selected dish to the cart.
    chosen = candidates[0]

    add_item(
        AddRequest(dish_id=chosen['dish']['id']),
        uid
    )

    users[uid]['last_dish_id'] = chosen['dish']['id']

    return {
        'reply': f"Added {chosen['dish']['name']} from {chosen['restaurant']['name']}. Here is your cart preview; I will not place it until you say yes.",
        'cart': cart_view(uid),
        'suggestions': [
            {
                'dish_id': chosen['dish']['id'],
                'dish': chosen['dish']['name'],
                'restaurant': chosen['restaurant']['name'],
                'price': chosen['dish']['price'],
                'eta_minutes': chosen['eta_minutes']
            }
        ],
        'tool_calls': [
            'search_restaurants',
            'add_to_cart',
            'view_cart'
        ],
        'requires_confirmation': True
    }

# MCP Streamable HTTP. Auth middleware binds the incoming bearer token to each tool invocation.
# MCP Streamable HTTP with bearer-token authentication
try:
    from mcp.server.fastmcp import FastMCP
    from mcp.server.transport_security import TransportSecuritySettings
    from contextvars import ContextVar
    from starlette.types import ASGIApp, Scope, Receive, Send

    # Stores the authenticated user for the current MCP request.
    mcp_user = ContextVar("mcp_user", default=None)

    # Create the MCP server.
    mcp = FastMCP(
        "Twiggy Genie",
        stateless_http=True,
        json_response=True,
        streamable_http_path="/",
        transport_security=TransportSecuritySettings(
            allowed_hosts=[
                "twiggy-genie-m77d.onrender.com",
                "twiggy-genie-m77d.onrender.com:*"
            ]
        )
    )

    def current_user():
        uid = mcp_user.get()

        if not uid or uid not in users:
            raise ValueError("Valid Authorization: Bearer <token> required")

        return uid

    # TOOL 1: Search restaurants and dishes.
    @mcp.tool()
    def search_restaurants(
        city: str = "",
        cuisine: str = "",
        max_price: Optional[float] = None,
        max_eta: Optional[int] = None,
        query: str = ""
    ) -> list[dict]:
        """Search open restaurants and dishes matching the user's food profile."""

        uid = current_user()

        result = search(
            SearchRequest(
                city=city or None,
                cuisine=cuisine or None,
                max_price=max_price,
                max_eta=max_eta,
                query=query or None
            ),
            uid
        )

        return [
            {
                "dish_id": x["dish"]["id"],
                "dish": x["dish"]["name"],
                "price": x["dish"]["price"],
                "veg_type": x["dish"]["veg_type"],
                "spice_level": x["dish"]["spice_level"],
                "restaurant_id": x["restaurant"]["id"],
                "restaurant": x["restaurant"]["name"],
                "eta_minutes": x["eta_minutes"]
            }
            for x in result[:30]
        ]

    # TOOL 2: Get restaurant menu.
    @mcp.tool()
    def get_menu(restaurant_id: str) -> dict:
        """Get a restaurant's menu and identify dishes safe for the user."""

        uid = current_user()

        if restaurant_id not in restaurants:
            raise ValueError("Restaurant not found")

        profile = users[uid]["profile"]
        restaurant = restaurants[restaurant_id]

        return {
            "restaurant": restaurant,
            "dishes": [
                dict(d, eligible=safe_dish(d, profile))
                for d in by_rest[restaurant_id]
            ]
        }

    # TOOL 3: Add dish to cart.
    @mcp.tool()
    def add_to_cart(dish_id: str, quantity: int = 1) -> dict:
        """Add a dish after checking diet, allergens and restaurant availability."""

        uid = current_user()

        return add_item(
            AddRequest(dish_id=dish_id, quantity=quantity),
            uid
        )

    # TOOL 4: View cart.
    @mcp.tool()
    def view_cart() -> dict:
        """View the current user's cart and total price."""

        return cart_view(current_user())

    # Helper used by the preview tool.
        # Helper used by the preview tool.
    def preview_order_impl(uid: str) -> dict:
        total, eta = validate_cart(uid)

        # Invalidate any previous confirmation.
        old_confirmation = users[uid].pop('pending_confirmation', None)
        if old_confirmation:
            confirmations.pop(old_confirmation, None)

        # High-value orders require separate approval.
        if total > 2000:
            users[uid]['pending_high_value'] = {
                'total': total,
                'cart': [x.copy() for x in cart_for(uid)],
                'address': users[uid]['profile'].get('address', '')
            }

            return {
                "requires_extra_confirmation": True,
                "total": total,
                "message": (
                    "Your cart is above ₹2,000. "
                    "Approve this exact amount before proceeding."
                )
            }

        # A normal preview clears any previous high-value request.
        users[uid].pop('pending_high_value', None)

        confirmation_id = secrets.token_urlsafe(24)

        confirmations[confirmation_id] = {
            "user": uid,
            "expires": time.time() + 300,
            "total": total,
            "address": users[uid]["profile"].get("address", ""),
            "cart": [x.copy() for x in cart_for(uid)]
        }

        users[uid]["pending_confirmation"] = confirmation_id

        return {
            "confirmation_id": confirmation_id,
            "expires_in_seconds": 300,
            "total": total,
            "eta_minutes": eta,
            "items": cart_view(uid)["items"],
            "message": "Review the order and obtain explicit user confirmation."
        }

    # TOOL 5: Preview order.
    @mcp.tool()
    def preview_order() -> dict:
        """Validate cart and generate a five-minute confirmation ID."""

        return preview_order_impl(current_user())
        # TOOL 6: Approve a high-value order.
    @mcp.tool()
    def approve_high_value_order(approved_total: float) -> dict:
        """Approve the exact total of a high-value cart without placing the order."""

        uid = current_user()

        return confirm_high_value_order(
            HighValueConsentRequest(approved_total=approved_total),
            uid
        )

    # TOOL 6: Place order.
    @mcp.tool()
    def place_order(confirmation_id: str) -> dict:
        """Place an order only with a valid, unexpired confirmation ID."""

        uid = current_user()

        return place_order_api(
            PlaceRequest(confirmation_id=confirmation_id),
            uid
        )

    # TOOL 7: Track order.
    @mcp.tool()
    def track_order(order_id: str) -> dict:
        """Track an order belonging to the authenticated user."""

        return track_order_api(order_id, current_user())

    # TOOL 8: Cancel order.
    @mcp.tool()
    def cancel_order(order_id: str) -> dict:
        """Cancel an eligible order belonging to the authenticated user."""

        return cancel_order_api(order_id, current_user())

    # Pure ASGI middleware for MCP bearer-token authentication.
    class MCPAuthMiddleware:

        def __init__(self, app: ASGIApp):
            self.app = app

        async def __call__(
            self,
            scope: Scope,
            receive: Receive,
            send: Send
        ):
            # Only authenticate MCP HTTP requests.
            if scope["type"] != "http":
                await self.app(scope, receive, send)
                return

            path = scope.get("path", "")

            if path != "/mcp" and not path.startswith("/mcp/"):
                await self.app(scope, receive, send)
                return

            # Read Authorization header.
            headers = {
                key.lower(): value
                for key, value in scope.get("headers", [])
            }

            auth_header = headers.get(b"authorization", b"").decode(
                "latin-1"
            )

            scheme, separator, credentials = auth_header.partition(" ")

            token = (
                credentials.strip()
                if separator and scheme.lower() == "bearer"
                else ""
            )
            # Reject missing or invalid tokens.
            if not token or token not in users:
                body = json.dumps({
                    "error": "Valid bearer token required"
                }).encode("utf-8")

                await send({
                    "type": "http.response.start",
                    "status": 401,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode())
                    ]
                })

                await send({
                    "type": "http.response.body",
                    "body": body
                })

                return

            # Keep the authenticated identity available during
            # the entire MCP request, including tool execution.
            context_token = mcp_user.set(token)

            try:
                await self.app(scope, receive, send)
            finally:
                mcp_user.reset(context_token)

    # Register middleware and mount MCP application.
    
    # Register middleware and mount MCP application.
    app.add_middleware(MCPAuthMiddleware)
    app.mount("/mcp/", mcp.streamable_http_app())

    # Start and stop the MCP session manager with FastAPI
    from contextlib import asynccontextmanager

    previous_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def combined_lifespan(application):
        async with previous_lifespan(application):
            async with mcp.session_manager.run():
                yield

    app.router.lifespan_context = combined_lifespan

except Exception as e:
    print("MCP initialization failed:", repr(e))


FRONT=ROOT/'frontend'
if FRONT.exists(): app.mount('/app',StaticFiles(directory=FRONT,html=True),name='frontend')

