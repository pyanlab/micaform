"""Check app string coverage, format fields, language selection and user text."""
import ast, os, re, string, sys, tempfile
from pathlib import Path
from unittest.mock import patch
root=Path(sys.argv[1]).resolve()
sys.path.insert(0,str(root))
import i18n

keys=set()
for path in root.glob('*.py'):
    tree=ast.parse(path.read_text())
    for node in ast.walk(tree):
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='tr':
            keys.add(ast.literal_eval(node.args[0]))
assert keys==i18n.ENGLISH.keys(), keys.symmetric_difference(i18n.ENGLISH)
def fields(text):
    return [v[1:] for v in string.Formatter().parse(text) if v[1] is not None]
for key, value in i18n.ENGLISH.items():
    assert fields(key)==fields(value) and value.strip() and not re.search('[а-яё]',value,re.I),key
with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {'LANG':'ru_RU.UTF-8'},clear=True):
    i18n.PREFERENCE=Path(folder)/'language'
    assert i18n.resolve(i18n.preference())=='ru'
    i18n.PREFERENCE.write_text('en')
    assert i18n.resolve(i18n.preference())=='en'
    i18n.PREFERENCE.write_text('invalid')
    os.environ['LC_ALL']='fr_FR.UTF-8'
    assert i18n.resolve(i18n.preference())=='en'
    assert i18n.resolve('ru')=='ru'
print(len(keys),'translated messages verified')
