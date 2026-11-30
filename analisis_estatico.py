"""Inspección estática básica reproducible, no equivale a auditoría SonarQube."""
import ast, json
from pathlib import Path
root=Path(__file__).parent; tree=ast.parse((root/'app.py').read_text(encoding='utf-8')); funcs=[n for n in ast.walk(tree) if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))]; rows=[]
for f in funcs:
    decisions=sum(isinstance(n,(ast.If,ast.IfExp,ast.For,ast.While,ast.ExceptHandler,ast.comprehension)) for n in ast.walk(f));rows.append({'funcion':f.name,'linea':f.lineno,'decisiones_aprox':decisions})
report={'sintaxis':'válida','funciones':len(funcs),'funciones_con_mas_decisiones':sorted(rows,key=lambda r:r['decisiones_aprox'],reverse=True)[:8],'limitacion':'Conteo aproximado de nodos AST; no es complejidad ciclomática formal ni análisis de seguridad exhaustivo.'};(root/'evidencias'/'analisis_estatico.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf8');print(json.dumps(report,indent=2,ensure_ascii=False))
