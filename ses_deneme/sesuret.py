import sys,json; sys.path.insert(0,'/home/kullanici/.local/share/corridor-local/asistan')
from ses import Voice
v=Voice()
for i,t in enumerate(json.load(open('/tmp/cumleler.json'))): open(f'/tmp/ses_{i}.wav','wb').write(v.wav(t))
