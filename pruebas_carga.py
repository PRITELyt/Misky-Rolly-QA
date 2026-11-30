"""Carga controlada local: 20 clientes, consulta GET, sin tocar datos reales."""
import tempfile, threading, time, json, math, urllib.request, concurrent.futures, platform, os
from pathlib import Path
from app import make_server

def main():
    report=[]
    with tempfile.TemporaryDirectory() as td:
        s=make_server(Path(td)/'load.db',0);threading.Thread(target=s.serve_forever,daemon=True).start();url=f'http://127.0.0.1:{s.server_port}/'
        try:
            for workers in [5,10,20]:
                def worker(_):
                    start=time.perf_counter(); errors=0
                    try:
                        with urllib.request.urlopen(url,timeout=10) as r:r.read();errors=int(r.status!=200)
                    except Exception:errors=1
                    return (1000*(time.perf_counter()-start),errors)
                t=time.perf_counter()
                with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool: vals=list(pool.map(worker,range(100)))
                duration=time.perf_counter()-t; times=sorted(x[0] for x in vals); report.append({'concurrencia_max':workers,'solicitudes':len(vals),'errores':sum(x[1] for x in vals),'p95_ms':round(times[math.ceil(.95*len(times))-1],2),'promedio_ms':round(sum(times)/len(times),2),'duracion_s':round(duration,3),'rps':round(len(times)/duration,2)})
        finally:s.shutdown();s.server_close()
    d={'alcance':'Solo GET catálogo; prueba corta local, no equivale a 5 minutos ni flujo de confirmación','entorno':platform.platform(),'python':platform.python_version(),'cpu_logicas':os.cpu_count(),'resultados':report};path=Path(__file__).parent/'evidencias'/'carga.json';path.write_text(json.dumps(d,indent=2,ensure_ascii=False),encoding='utf8');print(json.dumps(d,indent=2,ensure_ascii=False))
if __name__=='__main__':main()
