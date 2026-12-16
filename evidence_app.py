"""Windows GUI for real command output and native window-only captures. Run from project root."""
import tkinter as tk
from PIL import ImageGrab
from pathlib import Path
import subprocess,sys,csv,time,os,datetime,shutil
from statistics import mean
import argparse
ap=argparse.ArgumentParser()
ap.add_argument('--python',default=sys.executable)
ap.add_argument('--out',default='captures')
args=ap.parse_args()
out=Path(args.out)
out.mkdir(exist_ok=True)
win=tk.Tk()
win.title('SEG2102 | Cache policy benchmark')
win.geometry('1260x870')
win.configure(bg='#f2f6f9')
navy='#112942';teal='#007c71';red='#b74820'
def start(title,sub):
    for x in win.winfo_children():x.destroy()
    tk.Label(win,text='SEG2102     /     CACHE EVICTION                                      PYTHON TRACE REPLAY     •     NO LIVE REDIS',bg=navy,fg='white',anchor='w',padx=30,pady=14,font=('Segoe UI',13,'bold')).pack(fill='x')
    tk.Label(win,text=title,anchor='w',bg='#f2f6f9',fg=navy,font=('Segoe UI',22,'bold')).pack(fill='x',padx=30,pady=(15,0))
    tk.Label(win,text=sub,bg='#f2f6f9',anchor='w',fg=teal,font=('Consolas',13)).pack(fill='x',padx=30,pady=6)
    win.update()
def shot(file):
    win.update_idletasks();win.update()
    im=ImageGrab.grab(window=int(win.wm_frame(),16))
    if im.width<1100 or im.getbbox() is None: raise RuntimeError('Window capture unavailable')
    im.save(out/(file+'.png'))
def execute(file,title,command):
    start(title,'python '+' '.join(command))
    footer=tk.Label(win,text='Running...',anchor='w',font=('Segoe UI',12,'bold'),fg=teal,bg='#f2f6f9')
    footer.pack(side='bottom',fill='x',padx=30,pady=10)
    body=tk.Text(win,bg='white',fg=navy,padx=18,pady=10,bd=0,font=('Consolas',12),wrap='none')
    body.pack(fill='both',expand=True,padx=30)
    win.update()
    t=time.monotonic()
    proc=subprocess.Popen([args.python,'-u']+command,stderr=subprocess.STDOUT,stdout=subprocess.PIPE,text=True)
    result=[]
    while True:
        line=proc.stdout.readline()
        if not line:break
        result.append(line)
        body.insert('end',line);body.see('end');win.update()
    code=proc.wait()
    footer.configure(text=f'Exit {code}    |    {time.monotonic()-t:.2f} s    |    '+datetime.datetime.now().astimezone().isoformat(timespec='seconds'))
    (out/(file+'.txt')).write_text(''.join(result),encoding='utf8')
    shot(file)
    if code:raise SystemExit(code)
    print(file,'captured',flush=True)

def rows(name):
    with open('results/'+name+'.csv') as f:return list(csv.DictReader(f))
def canvas(title,subtitle):
    start(title,subtitle)
    c=tk.Canvas(win,bg='white',width=1190,height=685,highlightthickness=0)
    c.pack(pady=10)
    return c
def label(c,x,y,s,anchor='w',size=13,col=navy):
    c.create_text(x,y,text=s,anchor=anchor,font=('Segoe UI',size),fill=col)
def graphs():
    c=canvas('Misses immediately after the popularity shift','results/summary.csv    |    5,000 slots    |    10 seeds    |    lower is better')
    data=sorted((float(r['post_miss']),r['policy']) for r in rows('summary') if r['kind']=='abrupt' and r['capacity']=='5000')
    label(c,30,32,'Mean misses in requests 60,001–70,000',size=15)
    for j,(v,p) in enumerate(data):
        y=88+j*59
        label(c,30,y,'WSA-HCE' if p=='full' else p.upper())
        col=red if p=='full' else teal if p=='fixed' else '#52708e'
        c.create_rectangle(190,y-15,190+v*.216,y+15,fill=col,outline='')
        label(c,205+v*.216,y,f'{v:,.1f}',col=col)
    for j in range(5):label(c,190+j*216,610,f'{j*1000:,}','center',11)
    label(c,30,650,'The fixed and monitored hybrids use the same decisions. Each bar starts at zero.',size=12)
    shot('04_misses')
    c=canvas('Hit ratio before and after the shift','results/curves.csv    |    mean of 10 seeds    |    each point represents 1,000 requests')
    x=lambda t:100+(t-55000)/20000*1030
    y=lambda h:570-(h-58)*34
    for v in range(58,73,2):
        c.create_line(100,y(v),1130,y(v),fill='#d9e2eb')
        label(c,83,y(v),str(v)+'%','e',11)
    for j in range(55,76,5):label(c,x(j*1000),598,str(j)+'k','center',12)
    c.create_line(x(60000),75,x(60000),570,dash=(6,5),fill=navy)
    label(c,x(60000)+10,80,'shift after 60k',size=11)
    for i,(p,col) in enumerate([('arc',navy),('fixed',teal),('full',red)]):
        pts=[(x(int(r['block_end'])),y(float(r['hit_pct']))) for r in rows('curves') if r['policy']==p and r['capacity']=='5000' and 55000<=int(r['block_end'])<=75000]
        c.create_line(*pts,fill=col,width=3)
        for u,v in pts:c.create_oval(u-4,v-4,u+4,v+4,fill=col,outline='')
        label(c,115+225*i,35,'● '+('WSA-HCE' if p=='full' else p.upper()),col=col)
    label(c,615,645,'Request index at block end','center')
    shot('05_recovery')
    c=canvas('Paired differences in the primary experiment','results/pairs.csv    |    WSA-HCE minus fixed    |    positive values indicate extra misses')
    data=[(r['seed'],int(r['delta'])) for r in rows('pairs') if r['kind']=='abrupt' and r['capacity']=='5000']
    for v in range(0,151,30):
        c.create_line(90,550-v*3,1140,550-v*3,fill='#d9e2eb')
        label(c,70,550-v*3,str(v),'e',11)
    for j,(seed,v) in enumerate(data):
        u=150+j*103
        c.create_rectangle(u-26,550-v*3,u+26,550,fill=red,outline='')
        label(c,u,530-v*3,str(v),'center')
        label(c,u,577,seed,'center')
    label(c,90,38,'Additional misses per 10,000 requests',size=15)
    label(c,610,634,'Trace seed','center')
    shot('06_pairs')
execute('01_tests','Automated checks',['-m','unittest','discover','-s','tests','-v'])
execute('02_replay','Re-execution and decision verification',['verify.py'])
execute('03_analysis','Paired analysis and trace verification',['analyze.py'])
graphs()
win.destroy()
