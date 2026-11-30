"""Demostración local de selección semántica con clasificador supervisado Naive Bayes.
No utiliza Testim ni servicios externos. No modifica el código de producción."""
import re, math, json
from collections import Counter
from pathlib import Path
# ejemplos sintéticos etiquetados para controles del flujo
TRAIN={'confirmar':['confirmar pedido','finalizar compra','reservar pedido','confirmar reserva','registrar pedido','enviar pedido'], 'agregar':['agregar producto','añadir helado','sumar producto','agregar al carrito'], 'quitar':['quitar producto','eliminar helado','retirar del carrito'], 'consultar':['consultar pedido','ver estado','buscar pedido','rastrear reserva']}
def words(s):return re.findall(r'\w+',s.lower())
def classify(text):
    counts={k:Counter(w for ex in examples for w in words(ex)) for k,examples in TRAIN.items()}; vocab=set(w for c in counts.values() for w in c); tokens=[w for w in words(text) if w in vocab]
    if not tokens:return None,0.0
    scores={k:sum(math.log((c[t]+1)/(sum(c.values())+len(vocab))) for t in tokens) for k,c in counts.items()}; best=max(scores,key=scores.get); z=sum(math.exp(v-scores[best]) for v in scores.values());return best,1/z

def recover(controls,old_id,intent):
    for c in controls:
        if c['id']==old_id and c['role']=='button' and classify(c['text'])[0]==intent:return c['id'],'selector original'
    candidates=[]
    for c in controls:
        label,score=classify(c['text']);
        if c['role']=='button' and label==intent and score>=.58:candidates.append((score,c['id']))
    candidates.sort(reverse=True)
    if not candidates or len(candidates)>1 and candidates[0][0]-candidates[1][0]<.15:return None,'revisión humana'
    return candidates[0][1],'alternativa sugerida; requiere revisar aserción'

def main():
    original=[{'id':'confirm','text':'Confirmar pedido','role':'button'}]; changed=[{'id':'final-v2','text':'Finalizar pedido','role':'button'},{'id':'remove','text':'Quitar producto','role':'button'},{'id':'track','text':'Consultar pedido','role':'button'}]; ambiguous=[{'id':'a','text':'Finalizar pedido','role':'button'},{'id':'b','text':'Finalizar pedido','role':'button'}]
    cases=[('original',original,'confirm'),('id cambiado',changed,'final-v2'),('ambigüedad',ambiguous,None)];out=[]
    for name,controls,expected in cases:
        selected,reason=recover(controls,'confirm','confirmar');out.append({'caso':name,'esperado':expected,'obtenido':selected,'decision':reason,'aprobado':selected==expected});assert selected==expected
    dest=Path(__file__).parent/'evidencias'/'autocuracion.json';dest.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(out,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
