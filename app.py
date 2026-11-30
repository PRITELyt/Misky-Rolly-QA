"""Misky Rolly: prototipo académico local, Python estándar + SQLite."""
import html, json, os, re, secrets, sqlite3, threading, time, webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit
from pathlib import Path
from decimal import Decimal, InvalidOperation
from http.cookies import SimpleCookie
from contextlib import contextmanager
from hashlib import pbkdf2_hmac
from hmac import compare_digest

ROOT=Path(__file__).resolve().parent
PRODUCTS=[('Vainilla artesanal','Vainilla suave con crema','8.00','🍦','#f3d9a3'),('Chocolate intenso','Cacao y trozos de chocolate','12.00','🍫','#c7a18a'),('Fresa fresca','Fresa con un toque de leche','9.00','🍓','#f7bac8'),('Mango tropical','Mango refrescante','10.00','🥭','#f5cb7c'),('Oreo cookies','Galletas y crema','11.00','🍪','#d6c9e7'),('Maracuyá','Fruta y un toque ácido','9.00','🍨','#e3d89f')]
STATES={'Pendiente':['En preparación','Cancelado'],'En preparación':['Listo para recojo','Cancelado'],'Listo para recojo':['Entregado'],'Entregado':[],'Cancelado':[]}

def esc(v): return html.escape(str(v),quote=True)
def money(c): return f'S/ {c/100:.2f}'
def cents(v):
    try:
        n=Decimal(str(v))
        if not (n.is_finite() and 0<n<=1000 and n==n.quantize(Decimal('.01'))): raise ValueError('Precio inválido.')
        return int(n*100)
    except (InvalidOperation,AssertionError,ValueError,OverflowError): raise ValueError('Precio inválido.')
def quantity(v):
    if not re.fullmatch(r'[0-9]{1,2}',str(v)) or not 1<=int(v)<=20: raise ValueError('Cantidad entre 1 y 20.')
    return int(v)
def validate(name,phone,slot):
    if not 2<=len(name.strip())<=70 or not re.fullmatch(r"[\w ÁÉÍÓÚáéíóúÑñ.'-]+",name, re.UNICODE) or any(c.isdigit() for c in name): raise ValueError('Ingrese un nombre válido.')
    if not re.fullmatch(r'9\d{8}',phone): raise ValueError('Ingrese un celular peruano de 9 dígitos.')
    if slot not in ('11:00','13:00','15:00','17:00','19:00'): raise ValueError('Seleccione un horario de recojo.')
def total(items): return sum(int(i['price'])*int(i['qty']) for i in items)
def hash_password(p,salt): return pbkdf2_hmac('sha256',p.encode(),salt.encode(),180000).hex()

class Store:
    def __init__(self,path):
        self.path=str(path); self.sessions={}; self.lock=threading.RLock()
        with self.db() as c:
            c.executescript('''CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY,name TEXT NOT NULL,description TEXT,price INTEGER NOT NULL CHECK(price>0),icon TEXT,color TEXT,active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY, code TEXT UNIQUE, token TEXT UNIQUE, request_id TEXT UNIQUE, name TEXT, phone TEXT, slot TEXT, total INTEGER, status TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS lines(order_id INTEGER REFERENCES orders(id),product_id INTEGER REFERENCES products(id),name TEXT,price INTEGER,qty INTEGER CHECK(qty>0));
CREATE TABLE IF NOT EXISTS admin(salt TEXT, password TEXT);''')
            if not c.execute('SELECT 1 FROM products LIMIT 1').fetchone(): c.executemany('INSERT INTO products(name,description,price,icon,color) VALUES(?,?,?,?,?)',[(n,d,cents(p),i,co) for n,d,p,i,co in PRODUCTS])
            if not c.execute('SELECT 1 FROM admin').fetchone():
                salt=secrets.token_hex(16); c.execute('INSERT INTO admin VALUES(?,?)',(salt,hash_password(os.getenv('MISKY_ADMIN_PASSWORD','Misky2026!'),salt)))
    @contextmanager
    def db(self):
        c=sqlite3.connect(self.path,timeout=10); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON')
        try:
            yield c; c.commit()
        except Exception: c.rollback(); raise
        finally: c.close()
    def products(self):
        with self.db() as c: return [dict(r) for r in c.execute('SELECT * FROM products ORDER BY id')]
    def order(self,code,token=None):
        with self.db() as c:
            r=c.execute('SELECT * FROM orders WHERE code=?'+(' AND token=?' if token is not None else ''),(code,token) if token is not None else (code,)).fetchone()
            if not r: return None
            d=dict(r); d['items']=[dict(x) for x in c.execute('SELECT * FROM lines WHERE order_id=?',(r['id'],))]; return d
    def place(self,cart,name,phone,slot,request_id, notifier=lambda code:None):
        validate(name,phone,slot)
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE')
            old=c.execute('SELECT code,token FROM orders WHERE request_id=?',(request_id,)).fetchone()
            if old: return old['code'],old['token']
            if not cart: raise ValueError('El carrito está vacío.')
            items=[]
            for pid,q in cart.items():
                q=quantity(q); p=c.execute('SELECT * FROM products WHERE id=? AND active=1',(pid,)).fetchone()
                if not p: raise ValueError('Producto no disponible.')
                items.append({'product_id':pid,'name':p['name'],'price':p['price'],'qty':q})
            code='MR-'+secrets.token_hex(4).upper(); token=secrets.token_hex(12)
            oid=c.execute('INSERT INTO orders(code,token,request_id,name,phone,slot,total,status) VALUES(?,?,?,?,?,?,?,?)',(code,token,request_id,name.strip(),phone,slot,total(items),'Pendiente')).lastrowid
            c.executemany('INSERT INTO lines VALUES(?,?,?,?,?)',[(oid,i['product_id'],i['name'],i['price'],i['qty']) for i in items])
        notifier(code)
        return code,token
    def change(self,code,status):
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE'); r=c.execute('SELECT status FROM orders WHERE code=?',(code,)).fetchone()
            if not r or status not in STATES[r['status']]: raise ValueError('Transición de estado no permitida.')
            c.execute('UPDATE orders SET status=? WHERE code=?',(status,code))
    def auth(self,p):
        with self.db() as c: r=c.execute('SELECT * FROM admin').fetchone()
        return compare_digest(hash_password(p,r['salt']),r['password'])
    def session(self,cookie):
        with self.lock:
            sid=cookie if cookie in self.sessions else secrets.token_hex(24)
            s=self.sessions.setdefault(sid,{'cart':{},'csrf':secrets.token_hex(24),'request':secrets.token_hex(24),'admin':False,'expires':0,'last':None})
            return sid,s

CSS='''*{box-sizing:border-box}body{margin:0;background:#fffaf7;color:#352a31;font:16px/1.55 system-ui,Segoe UI,Arial,sans-serif}header{background:#fff;position:sticky;top:0;z-index:4;border-bottom:1px solid #f0e3de}.nav{max-width:1130px;margin:auto;display:flex;align-items:center;gap:18px;padding:15px 24px;flex-wrap:wrap}.brand{font-weight:900;font-size:24px;color:#9a3159;margin-right:auto;text-decoration:none;letter-spacing:-1px}.nav a:not(.brand){color:#55434a;text-decoration:none;font-weight:650;font-size:14px}main{max-width:1130px;margin:auto;padding:26px 24px 55px}.hero{background:#f8dce5;border-radius:25px;padding:42px;display:flex;justify-content:space-between;align-items:center;gap:16px}.hero h1{font-size:clamp(30px,5vw,58px);line-height:1.02;letter-spacing:-2px;margin:10px 0;color:#762c48}.hero .art{font-size:100px;filter:drop-shadow(0 10px 8px #9d486044)}.eyebrow{font-size:12px;letter-spacing:2px;font-weight:800;color:#8e3553;text-transform:uppercase}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:20px}.card{background:white;border:1px solid #f1e4df;border-radius:18px;overflow:hidden;box-shadow:0 5px 16px #55334409}.pad{padding:20px}.artbox{height:145px;display:grid;place-items:center;font-size:78px}.price{font-size:21px;font-weight:800;color:#8d3151}h2{font-size:25px;margin:27px 0 12px}h3{margin:0 0 5px}p{margin:8px 0 15px}.muted,small{color:#786c71}button,.btn{display:inline-block;border:0;border-radius:10px;background:#94395c;color:white;padding:10px 16px;font:inherit;font-weight:700;text-decoration:none;cursor:pointer}.secondary{background:#f3e7eb;color:#752b49}button:hover,.btn:hover{filter:brightness(.92)}a:focus-visible,button:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid #196d83;outline-offset:3px}input,select{padding:10px;border:1px solid #c9bfc4;border-radius:9px;background:white;font:inherit;max-width:100%;color:#352a31}label{display:block;font-weight:650;margin:10px 0 5px}form.inline{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.qty{width:70px}.alert{padding:13px;background:#fce2dd;border-radius:10px;color:#8f2424;margin-bottom:15px}.ok{background:#e4f4e8;color:#275e38}.panel{background:#fff;border:1px solid #eee0da;border-radius:18px;padding:22px;margin:15px 0}.split{display:grid;grid-template-columns:2fr 1fr;gap:20px}.tablewrap{overflow:auto}table{width:100%;border-collapse:collapse;text-align:left}td,th{padding:12px;border-bottom:1px solid #eee4e0;vertical-align:top}th{font-size:13px;color:#786c71}footer{text-align:center;color:#786c71;border-top:1px solid #eee0da;padding:23px;font-size:13px}.badge{display:inline-block;background:#f5e5c7;border-radius:40px;padding:5px 10px;font-weight:700;font-size:13px}.wide{width:100%}.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px}.stats strong{font-size:32px;display:block;color:#94395c}@media(max-width:650px){.split{grid-template-columns:1fr}.hero{padding:25px}.hero .art{font-size:60px}main{padding:18px 14px}.nav{padding:12px;gap:10px}.grid{grid-template-columns:1fr 1fr;gap:10px}.card .pad{padding:12px}.artbox{height:100px;font-size:55px}}@media(max-width:380px){.grid{grid-template-columns:1fr}}'''

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def setup_session(self):
        cookie=SimpleCookie(); cookie.load(self.headers.get('Cookie','')); m=cookie.get('sid'); self.sid,self.s=self.server.store.session(m.value if m else '')
    @property
    def store(self): return self.server.store
    def allowed(self): return self.s['admin'] and time.time()<self.s['expires']
    def send(self,body,status=200,typ='text/html; charset=utf-8',location=None):
        data=body.encode(); self.send_response(status); self.send_header('Content-Type',typ); self.send_header('Content-Length',str(len(data))); self.send_header('Set-Cookie',f'sid={self.sid}; HttpOnly; SameSite=Strict; Path=/'); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('X-Frame-Options','DENY'); self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        if location:self.send_header('Location',location)
        self.end_headers(); self.wfile.write(data)
    def redirect(self,path): self.send('',303,location=path)
    def page(self,title,content,status=200):
        self.send(f'''<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(title)} | Misky Rolly</title><style>{CSS}</style></head><body><header><nav class="nav"><a class="brand" href="/">🍦 Misky Rolly</a><a href="/">Catálogo</a><a href="/cart">Mi pedido ({sum(self.s['cart'].values())})</a><a href="/track">Consultar pedido</a><a href="/admin">Administración</a></nav></header><main>{content}</main><footer>Misky Rolly · Chincha · Prototipo académico 2026 · Datos de demostración, no realizar pedidos reales.</footer></body></html>''',status)
    def form(self,action,content,cls=''): return f'<form method="post" action="{action}" class="{cls}"><input type="hidden" name="csrf" value="{self.s["csrf"]}">{content}</form>'
    def error(self,msg,status=400): self.page('Aviso',f'<div class="alert" role="alert">{esc(msg)}</div><a class="btn secondary" href="/cart">Volver al pedido</a> <a class="btn secondary" href="/">Catálogo</a>',status)
    def do_GET(self):
        self.setup_session(); u=urlsplit(self.path); p=u.path; q=parse_qs(u.query)
        if p=='/':
            cards=''
            for x in self.store.products():
                if not x['active']:continue
                f=self.form('/add',f'<input type="hidden" name="id" value="{x["id"]}"><input aria-label="Cantidad de {esc(x["name"])}" class="qty" type="number" name="qty" min="1" max="20" value="1"><button data-testid="add-{x["id"]}">Agregar</button>','inline')
                cards+=f'<article class="card"><div class="artbox" style="background:{x["color"]}">{x["icon"]}</div><div class="pad"><h3><a href="/product?id={x["id"]}">{esc(x["name"])}</a></h3><p class="muted">{esc(x["description"])}</p><p class="price">{money(x["price"])}</p>{f}</div></article>'
            self.page('Catálogo',f'<section class="hero"><div><div class="eyebrow">Chincha · Recojo en tienda</div><h1>Un momento<br>más dulce.</h1><p>Elige tus sabores favoritos, reserva tu pedido y recógelo en tienda.</p><a class="btn" href="#catalogo">Ver sabores</a></div><div class="art" aria-hidden="true">🍨</div></section><h2 id="catalogo">Nuestros sabores</h2><p class="muted">Catálogo de demostración · precios referenciales</p><div class="grid">{cards}</div>')
        elif p=='/product':
            x=next((x for x in self.store.products() if str(x['id'])==q.get('id',[''])[0] and x['active']),None)
            if not x:return self.error('Producto no disponible.',404)
            f=self.form('/add',f'<input type="hidden" name="id" value="{x["id"]}"><input class="qty" aria-label="Cantidad" name="qty" type="number" min="1" max="20" value="1"><button>Agregar al pedido</button>','inline')
            self.page(x['name'],f'<div class="panel"><div class="artbox" style="background:{x["color"]}">{x["icon"]}</div><h2>{esc(x["name"])}</h2><p>{esc(x["description"])}</p><p class="price">{money(x["price"])}</p>{f}<p><a href="/">Volver al catálogo</a></p></div>')
        elif p=='/cart':
            rows=''; items=[]
            for x in self.store.products():
                qty=self.s['cart'].get(x['id'],0)
                if not qty:continue
                items.append(dict(x,qty=qty)); f=self.form('/update',f'<input type="hidden" name="id" value="{x["id"]}"><input class="qty" aria-label="Cantidad de {esc(x["name"])}" type="number" min="1" max="20" name="qty" value="{qty}"><button class="secondary">Actualizar</button>','inline'); rm=self.form('/remove',f'<input type="hidden" name="id" value="{x["id"]}"><button class="secondary">Quitar</button>')
                rows+=f'<tr><td>{esc(x["name"])} {"(agotado)" if not x["active"] else ""}</td><td>{money(x["price"])}</td><td>{f}</td><td>{money(x["price"]*qty)}</td><td>{rm}</td></tr>'
            if not items:return self.page('Carrito','<h1>Mi pedido</h1><div class="panel">Tu carrito está vacío. <a href="/">Elige tus helados</a>.</div>')
            f=self.form('/checkout',f'<input type="hidden" name="request" value="{self.s["request"]}"><label for="name">Nombre completo</label><input class="wide" id="name" name="name" required maxlength="70" placeholder="Usuario Prueba"><label for="phone">Celular</label><input class="wide" id="phone" name="phone" required inputmode="numeric" maxlength="9" placeholder="999000111"><label for="slot">Horario de recojo</label><select class="wide" id="slot" name="slot" required><option value="">Seleccione</option>'+''.join(f'<option>{x}</option>' for x in ('11:00','13:00','15:00','17:00','19:00'))+'</select><p><button class="wide" data-testid="confirm">Confirmar pedido</button></p>')
            self.page('Carrito',f'<h1>Mi pedido</h1><div class="split"><section class="panel tablewrap"><h2>Productos seleccionados</h2><table><thead><tr><th>Producto</th><th>Precio</th><th>Cantidad</th><th>Subtotal</th><th>Acción</th></tr></thead><tbody>{rows}</tbody></table><h2>Total: <span data-testid="total">{money(total(items))}</span></h2><a href="/">Seguir comprando</a></section><section class="panel"><h2>Datos de recojo</h2>{f}</section></div>')
        elif p=='/confirmed':
            d=self.store.order(*self.s['last']) if self.s['last'] else None
            if not d:return self.error('No hay confirmación en esta sesión.',404)
            self.page('Confirmación',f'<div class="panel"><div class="alert ok" role="alert">Pedido registrado correctamente</div><h1>¡Gracias por tu pedido!</h1><h2 data-testid="order-code">{esc(d["code"])}</h2><p>Clave privada de consulta: <strong data-testid="order-token">{esc(d["token"])}</strong></p><p>Guarda ambos datos para consultar el estado.</p><p>Recojo: {esc(d["slot"])} · Total: {money(d["total"])}</p><span class="badge">{esc(d["status"])}</span><p><a class="btn" href="/track">Consultar pedido</a></p></div>')
        elif p=='/track':self.track()
        elif p=='/login':
            f=self.form('/login','<label for="password">Contraseña</label><input id="password" type="password" name="password" required><p><button>Ingresar</button></p>'); self.page('Administración',f'<div class="panel"><h1>Acceso del personal</h1><p>Entorno académico local.</p>{f}</div>')
        elif p=='/admin':
            if not self.allowed():return self.redirect('/login')
            with self.store.db() as c: orders=[dict(r) for r in c.execute('SELECT * FROM orders ORDER BY id DESC')]
            rows=''
            for d in orders:
                opts=''.join(f'<option>{esc(x)}</option>' for x in STATES[d['status']]); f=self.form('/status',f'<input type="hidden" name="code" value="{esc(d["code"])}"><select aria-label="Nuevo estado" name="status">{opts}</select><button>Guardar</button>','inline') if opts else 'Finalizado'
                rows+=f'<tr><td><a href="/admin/order?code={esc(d["code"])}">{esc(d["code"])}</a></td><td>{esc(d["name"])}</td><td>{esc(d["slot"])}</td><td>{money(d["total"])}</td><td><span class="badge">{esc(d["status"])}</span></td><td>{f}</td></tr>'
            ps=''
            for x in self.store.products():ps+=self.form('/product/update',f'<input type="hidden" name="id" value="{x["id"]}"><strong>{esc(x["name"])}</strong><input aria-label="Precio" name="price" value="{x["price"]/100:.2f}" required><select aria-label="Disponibilidad" name="active"><option value="1" {"selected" if x["active"] else ""}>Disponible</option><option value="0" {"selected" if not x["active"] else ""}>Agotado</option></select><button class="secondary">Actualizar producto</button>','inline')
            self.page('Panel administrativo',f'<h1>Panel de administración</h1><div class="stats"><div class="panel">Pedidos<strong>{len(orders)}</strong></div><div class="panel">Pendientes<strong>{sum(d["status"]=="Pendiente" for d in orders)}</strong></div><div class="panel">Entregados<strong>{sum(d["status"]=="Entregado" for d in orders)}</strong></div></div><section class="panel tablewrap"><h2>Pedidos registrados</h2><table><tr><th>Código</th><th>Cliente</th><th>Recojo</th><th>Total</th><th>Estado</th><th>Acción</th></tr>{rows}</table></section><section class="panel"><h2>Gestión de catálogo</h2>{ps}</section>{self.form("/logout","<button>Cerrar sesión</button>")}')
        elif p=='/admin/order':
            if not self.allowed():return self.error('Acceso denegado.',403)
            d=self.store.order(q.get('code',[''])[0]);
            if not d:return self.error('Pedido no encontrado.',404)
            self.page('Detalle de pedido',f'<div class="panel"><h1>{esc(d["code"])}</h1><p>{esc(d["name"])} · {esc(d["phone"])} · {esc(d["slot"])}</p>'+''.join(f'<p>{esc(i["name"])} × {i["qty"]} · {money(i["price"]*i["qty"])}</p>' for i in d['items'])+f'<h2>Total: {money(d["total"])}</h2><span class="badge">{esc(d["status"])}</span><p><a href="/admin">Volver</a></p></div>')
        else:self.error('Página no encontrada.',404)
    def track(self,d=None):
        f=self.form('/track','<label for="code">Código del pedido</label><input id="code" name="code" required><label for="token">Clave privada</label><input id="token" name="token" required><p><button>Consultar</button></p>'); result=f'<div class="alert ok" role="alert">{esc(d["code"])} · {esc(d["status"])} · Recojo {esc(d["slot"])}</div>' if d else ''; self.page('Consultar pedido',f'<div class="panel"><h1>Consulta tu pedido</h1>{result}{f}</div>')
    def do_POST(self):
        self.setup_session(); p=urlsplit(self.path).path
        try:
            n=int(self.headers.get('Content-Length','0')); 
            if n>20000:return self.error('Solicitud demasiado extensa.',413)
            data=parse_qs(self.rfile.read(n).decode(),keep_blank_values=True); get=lambda k:data.get(k,[''])[0]
            if not compare_digest(get('csrf').encode(),self.s['csrf'].encode()):return self.error('Solicitud no autorizada.',403)
            if p in ('/status','/product/update','/logout') and not self.allowed():return self.error('Acceso denegado.',403)
            with self.store.lock:
                if p in ('/add','/update','/remove'):
                    pid=int(get('id')); x=next((x for x in self.store.products() if x['id']==pid),None)
                    if not x:raise ValueError('Producto inexistente.')
                    if p=='/remove':self.s['cart'].pop(pid,None)
                    else:
                        if not x['active']:raise ValueError('Producto no disponible.')
                        q=quantity(get('qty')); self.s['cart'][pid]=quantity(q+(self.s['cart'].get(pid,0) if p=='/add' else 0))
                    return self.redirect('/cart')
                if p=='/checkout':
                    req=get('request')
                    if req!=self.s['request']:
                        if req==self.s.get('previous') and self.s['last']:return self.redirect('/confirmed')
                        raise ValueError('Solicitud de pedido caducada.')
                    self.s['last']=self.store.place(self.s['cart'],get('name'),get('phone'),get('slot'),req); self.s['cart'].clear(); self.s['previous']=req; self.s['request']=secrets.token_hex(24); return self.redirect('/confirmed')
                if p=='/track':
                    d=self.store.order(get('code').strip().upper(),get('token').strip());
                    if not d:return self.error('Código o clave privada incorrectos.',404)
                    return self.track(d)
                if p=='/login':
                    if not self.store.auth(get('password')):return self.error('Credenciales incorrectas.',401)
                    old=self.sid; self.sid=secrets.token_hex(24); self.store.sessions[self.sid]=self.s; self.store.sessions.pop(old,None); self.s['admin']=True; self.s['expires']=time.time()+1800; self.s['csrf']=secrets.token_hex(24); return self.redirect('/admin')
                if p=='/logout':self.s['admin']=False; self.s['expires']=0; self.s['csrf']=secrets.token_hex(24); return self.redirect('/')
                if p=='/status':self.store.change(get('code'),get('status')); return self.redirect('/admin')
                if p=='/product/update':
                    if get('active') not in ('0','1'):raise ValueError('Disponibilidad inválida.')
                    with self.store.db() as c:c.execute('UPDATE products SET price=?,active=? WHERE id=?',(cents(get('price')),int(get('active')),int(get('id'))))
                    return self.redirect('/admin')
            self.error('Operación desconocida.',404)
        except (ValueError,UnicodeError) as e:self.error(str(e))

def make_server(path,port=8000):
    s=ThreadingHTTPServer(('127.0.0.1',port),Handler); s.store=Store(path); return s
if __name__=='__main__':
    server=make_server(ROOT/'misky.sqlite3',int(os.getenv('PORT','8000'))); url=f'http://127.0.0.1:{server.server_port}'; print('Misky Rolly:',url,flush=True); print('Mantén esta ventana abierta. Ctrl+C para detener.',flush=True); threading.Timer(.7,lambda:webbrowser.open(url)).start()
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
