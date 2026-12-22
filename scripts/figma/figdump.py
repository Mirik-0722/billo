"""Print the layer tree of one frame: figdump.py canvas.json NODE_ID [x0 y0 x1 y1]."""
import json,sys
nodes=json.load(open(sys.argv[1]))['nodeChanges']
sys.argv=sys.argv[1:]
def gid(g): return f"{g['sessionID']}:{g['localID']}"
by={gid(n['guid']):n for n in nodes}
kids={}
for n in nodes:
    p=n.get('parentIndex')
    if p: kids.setdefault(gid(p['guid']),[]).append(n)
for k in kids: kids[k].sort(key=lambda n:n['parentIndex']['position'])
def col(p):
    c=p.get('color');
    if not c: return p.get('type')
    return '#%02X%02X%02X'%(round(c['r']*255),round(c['g']*255),round(c['b']*255))+('' if p.get('opacity',1)==1 else '@%.2f'%p['opacity'])
def walk(n,ox,oy,depth,region):
    t=n.get('transform',{}); x=ox+t.get('m02',0); y=oy+t.get('m12',0)
    s=n.get('size',{}); w,h=s.get('x',0),s.get('y',0)
    if n.get('visible',True) is False: return
    rx0,ry0,rx1,ry1=region
    inside = x<rx1 and x+w>rx0 and y<ry1 and y+h>ry0
    if inside and depth>0:
        fills=[col(p) for p in n.get('fillPaints',[]) if p.get('visible',True)]
        strokes=[col(p) for p in n.get('strokePaints',[]) if p.get('visible',True)]
        txt=n.get('textData',{}).get('characters','')
        fn=n.get('fontName',{}); fs=n.get('fontSize')
        r=n.get('cornerRadius')
        extra=[]
        if fills: extra.append('fill='+','.join(fills))
        if strokes: extra.append('stroke='+','.join(strokes)+'/%s'%n.get('strokeWeight'))
        if r: extra.append('r=%g'%r)
        if txt: extra.append('"%s" %s %s'%(txt.replace('\n','⏎')[:60],fn.get('style',''),fs))
        if n.get('stackMode'): extra.append('auto=%s gap=%s pad=%s,%s'%(n.get('stackMode'),n.get('stackSpacing'),n.get('stackHorizontalPadding'),n.get('stackVerticalPadding')))
        print('  '*depth+'%s %s [%g,%g %gx%g] %s'%(n['type'][:5],n.get('name','')[:30],x,y,w,h,' '.join(extra)))
    if inside or depth==0:
        for c in kids.get(gid(n['guid']),[]): walk(c,x,y,depth+1,region)
root=by[sys.argv[1]]
region=tuple(map(float,sys.argv[2:6])) if len(sys.argv)>5 else (0,0,1e9,1e9)
maxd=int(sys.argv[6]) if len(sys.argv)>6 else 99
walk(root,-root['transform']['m02'],-root['transform']['m12'],0,region)
