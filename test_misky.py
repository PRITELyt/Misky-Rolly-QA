import unittest, tempfile, threading, urllib.request, urllib.parse, http.cookiejar, re, time, json, os
from pathlib import Path
from unittest.mock import Mock
from app import make_server, quantity, validate, total, cents

class Client:
    def __init__(self,url): self.url=url; self.opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    def get(self,path='/'): return self.call(path)
    def call(self,path,data=None):
        try:
            with self.opener.open(self.url+path,urllib.parse.urlencode(data).encode() if data is not None else None,timeout=10) as r:return r.status,r.read().decode()
        except urllib.error.HTTPError as e:return e.code,e.read().decode()
    def post(self,path,**data):
        if 'csrf' not in data: data['csrf']=re.search(r'name="csrf" value="([^"]+)"',self.get('/login')[1]).group(1)
        return self.call(path,data)
    def add(self,p=1,q=1):return self.post('/add',id=p,qty=q)
    def checkout(self,**kwargs):
        h=self.get('/cart')[1]; req=re.search(r'name="request" value="([^"]+)"',h).group(1); d={'name':'Usuario Prueba','phone':'999000111','slot':'13:00','request':req}; d.update(kwargs); return self.post('/checkout',**d),d
    def order(self):
        self.add(); (status,h),_=self.checkout(); assert status==200
        return re.search(r'data-testid="order-code">([^<]+)',h).group(1),re.search(r'data-testid="order-token">([^<]+)',h).group(1)
    def login(self,p='Misky2026!'):return self.post('/login',password=p)

class QA(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(); cls.s=make_server(Path(cls.tmp.name)/'test.db',0); threading.Thread(target=cls.s.serve_forever,daemon=True).start(); cls.url=f'http://127.0.0.1:{cls.s.server_port}'
    @classmethod
    def tearDownClass(cls):cls.s.shutdown(); cls.s.server_close(); cls.tmp.cleanup()
    def setUp(self):self.c=Client(self.url)
    def test_F01_catalogo(self):self.assertIn('Vainilla artesanal',self.c.get()[1]);self.assertIn('Chocolate intenso',self.c.get()[1])
    def test_F02_detalle(self):self.assertIn('S/ 8.00',self.c.get('/product?id=1')[1])
    def test_F03_agregar(self):self.assertIn('S/ 16.00',self.c.add(1,2)[1])
    def test_F04_cantidades_invalidas(self):
        for q in (0,-1,21,'abc'):self.assertEqual(self.c.add(1,q)[0],400)
        self.assertIn('carrito está vacío',self.c.get('/cart')[1])
    def test_F05_actualizar(self):self.c.add();self.assertIn('S/ 24.00',self.c.post('/update',id=1,qty=3)[1])
    def test_F06_quitar(self):self.c.add();self.c.add(2);self.assertNotIn('Vainilla artesanal',self.c.post('/remove',id=1)[1])
    def test_F07_total(self):self.c.add(1,2);self.assertIn('S/ 28.00',self.c.add(2,1)[1])
    def test_F08_recalculo(self):self.c.add(1,2);self.c.add(2);self.assertIn('S/ 36.00',self.c.post('/update',id=1,qty=3)[1])
    def test_F09_datos_validos(self):self.c.add();self.assertEqual(self.c.checkout()[0][0],200)
    def test_F10_vacio(self):self.c.add();self.assertEqual(self.c.checkout(name='')[0][0],400)
    def test_F11_contacto(self):self.c.add();self.assertEqual(self.c.checkout(phone='abc')[0][0],400)
    def test_F12_confirmacion(self):code,token=self.c.order();self.assertRegex(code,r'^MR-[A-F0-9]{8}$');self.assertEqual(len(token),24)
    def test_F13_persistencia(self):code,token=self.c.order();d=self.s.store.order(code,token);self.assertEqual((d['total'],d['items'][0]['qty']),(800,1))
    def test_F14_duplicado(self):self.c.add();(s,h),d=self.c.checkout();h2=self.c.post('/checkout',**d)[1];self.assertEqual(re.search(r'order-code">([^<]+)',h).group(1),re.search(r'order-code">([^<]+)',h2).group(1))
    def test_F15_estado(self):code,token=self.c.order();self.assertIn('Pendiente',self.c.post('/track',code=code,token=token)[1])
    def test_F16_admin(self):code,_=self.c.order();self.c.login();self.assertIn(code,self.c.get('/admin')[1]);self.assertIn('S/ 8.00',self.c.get('/admin/order?code='+code)[1])
    def test_F17_transicion(self):code,_=self.c.order();self.c.login();self.assertEqual(self.c.post('/status',code=code,status='En preparación')[0],200);self.assertEqual(self.s.store.order(code)['status'],'En preparación')
    def test_F18_transicion_invalida(self):code,_=self.c.order();self.c.login();self.assertEqual(self.c.post('/status',code=code,status='Entregado')[0],400);self.assertEqual(self.s.store.order(code)['status'],'Pendiente')
    def test_F19_autorizacion(self):self.assertIn('Acceso del personal',self.c.get('/admin')[1]);self.assertEqual(self.c.post('/status',code='MR-TEST',status='Entregado')[0],403)
    def test_F20_vacio(self):self.assertIn('carrito está vacío',self.c.get('/cart')[1]);self.c.add();h=self.c.get('/cart')[1];req=re.search(r'name="request" value="([^"]+)"',h).group(1);self.c.post('/remove',id=1);self.assertEqual(self.c.post('/checkout',request=req,name='Usuario Prueba',phone='999000111',slot='13:00')[0],400)
    def test_NF06_entrada(self):self.c.add();self.assertEqual(self.c.checkout(name='<script>')[0][0],400)
    def test_NF07_roles(self):code,_=self.c.order();self.assertEqual(self.c.get('/admin/order?code='+code)[0],403);self.c.login();self.assertEqual(self.c.get('/admin/order?code='+code)[0],200)
    def test_NF08_privacidad(self):code,token=self.c.order();self.assertEqual(self.c.post('/track',code=code,token='incorrecto')[0],404);self.assertNotIn('999000111',self.c.get('/')[1]);self.assertNotIn(token,self.c.get('/')[1])
    def test_NF09_reintento(self):self.c.add();(_,h),d=self.c.checkout();self.assertIn('Pedido registrado',self.c.post('/checkout',**d)[1]) # reenvío; no simula corte físico
    def test_U01_cantidad(self):self.assertEqual(quantity('20'),20);self.assertRaises(ValueError,quantity,'21')
    def test_U02_total(self):self.assertEqual(total([{'price':800,'qty':2},{'price':1200,'qty':1}]),2800)
    def test_U03_validacion(self):validate('Usuario Prueba','999000111','11:00');self.assertRaises(ValueError,validate,'U','abc','11:00')
    def test_U04_precio(self):self.assertEqual(cents('8.25'),825);self.assertRaises(ValueError,cents,'-1')
    def test_I01_mock_notificador(self):m=Mock();code,_=self.s.store.place({1:1},'Usuario Prueba','999000111','13:00','mock1',notifier=m);m.assert_called_once_with(code)
    def test_I02_stub_notificador(self):seen=[];code,_=self.s.store.place({1:1},'Usuario Prueba','999000111','13:00','stub1',notifier=lambda x:seen.append(x));self.assertEqual(seen,[code])
    def test_I03_idempotencia(self):a=self.s.store.place({1:1},'Usuario Prueba','999000111','13:00','repeat');b=self.s.store.place({1:1},'Usuario Prueba','999000111','13:00','repeat');self.assertEqual(a,b)
    def test_C01_login_logout(self):self.assertEqual(self.c.login('incorrecta')[0],401);self.assertIn('Panel de administración',self.c.login()[1]);self.c.post('/logout');self.assertIn('Acceso del personal',self.c.get('/admin')[1])
    def test_C02_csrf(self):self.assertEqual(self.c.post('/add',id=1,qty=1,csrf='wrong')[0],403)
    def test_C03_agotado(self):self.c.login();self.c.post('/product/update',id=6,price='9.00',active='0');self.assertEqual(self.c.add(6)[0],400);self.c.post('/product/update',id=6,price='9.00',active='1')
    def test_C04_horario(self):self.c.add();self.assertEqual(self.c.checkout(slot='25:00')[0][0],400)
    def test_C05_entrega_completa(self):
        code,_=self.c.order();self.c.login()
        for st in ('En preparación','Listo para recojo','Entregado'):self.assertEqual(self.c.post('/status',code=code,status=st)[0],200)
        self.assertEqual(self.s.store.order(code)['status'],'Entregado')

if __name__=='__main__':unittest.main(verbosity=2)
