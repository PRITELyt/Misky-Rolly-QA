"""Pruebas de interfaz; requiere playwright y Chromium. Genera capturas reales."""
import tempfile, threading, os, json, time, re
from pathlib import Path
from app import make_server
from playwright.sync_api import sync_playwright
OUT=Path(__file__).parent/'evidencias'; OUT.mkdir(exist_ok=True)

def main():
    results=[]
    with tempfile.TemporaryDirectory() as td:
        s=make_server(Path(td)/'browser.db',0); threading.Thread(target=s.serve_forever,daemon=True).start(); url=f'http://127.0.0.1:{s.server_port}'
        try:
            with sync_playwright() as p:
                b=p.chromium.launch(headless=True,executable_path=os.getenv('CHROMIUM_PATH') or None,args=['--no-sandbox']); page=b.new_page(viewport={'width':1366,'height':900})
                def shot(name):page.screenshot(path=str(OUT/(name+'.png')),full_page=True)
                page.goto(url); assert page.get_by_text('Vainilla artesanal').count()>0; shot('01_catalogo'); results.append('Catálogo: OK')
                page.locator('input[name=qty]').first.fill('2'); page.get_by_test_id('add-1').click(); page.goto(url); page.get_by_test_id('add-2').click(); assert page.get_by_test_id('total').inner_text()=='S/ 28.00'; shot('02_carrito'); results.append('Carrito y total: OK')
                page.locator('#name').fill('Usuario Prueba'); page.locator('#phone').fill('abc'); page.locator('#slot').select_option('13:00'); page.get_by_test_id('confirm').click(); assert page.get_by_role('alert').is_visible(); shot('03_validacion'); results.append('Validación de contacto: OK')
                page.goto(url+'/cart'); page.locator('#name').fill('Usuario Prueba'); page.locator('#phone').fill('999000111'); page.locator('#slot').select_option('13:00'); shot('04_datos'); page.get_by_test_id('confirm').click(); code=page.get_by_test_id('order-code').inner_text(); token=page.get_by_test_id('order-token').inner_text(); shot('05_confirmacion'); results.append('Confirmación: OK')
                page.goto(url+'/admin'); shot('06_login'); page.locator('#password').fill('Misky2026!'); page.get_by_role('button',name='Ingresar').click(); assert page.get_by_text(code).is_visible(); shot('07_administracion'); results.append('Ingreso y administración: OK')
                for st in ['En preparación','Listo para recojo','Entregado']:
                    page.get_by_label('Nuevo estado').select_option(st);page.get_by_role('button',name='Guardar',exact=True).click()
                assert page.get_by_text('Entregado',exact=True).is_visible(); shot('08_entregado'); results.append('Transiciones y entrega: OK')
                page.goto(url+'/track');page.locator('#code').fill(code);page.locator('#token').fill(token);page.get_by_role('button',name='Consultar',exact=True).click();assert 'Entregado' in page.get_by_role('alert').inner_text();shot('09_consulta');results.append('Consulta privada: OK')
                for width in [360,768,1366]:
                    page.set_viewport_size({'width':width,'height':850}); page.goto(url); assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'); assert page.get_by_test_id('add-1').is_visible(); shot('10_responsive_'+str(width));results.append(f'Catálogo adaptable {width}px: OK')
                page.set_viewport_size({'width':1366,'height':850});page.goto(url);page.keyboard.press('Tab');assert page.evaluate('document.activeElement.tagName')=='A';results.append('Inicio de navegación por teclado: OK (parcial)')
                results.append('Navegador Chromium '+b.version); b.close()
        finally:s.shutdown();s.server_close()
    (OUT/'pruebas_navegador.txt').write_text('\n'.join(results)+'\n',encoding='utf-8');print('\n'.join(results))
if __name__=='__main__':main()
