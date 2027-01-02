# -*- coding: utf-8 -*-
"""HUNTER — مسح MACD 4C. يخدم على GitHub Actions كل ساعة ويكتب market.json و signals.json."""
import json
import datetime as dt
import urllib.request,os,time,bisect,urllib.request,urllib.parse,statistics as st,datetime as dt

COINS=["AAVE","ADA","ALGO","AVAX","BCH","BTC","DASH","DOGE","DOT","ETC","ETH","GALA","GRT","ICP","LINK","LTC","MANA","NEAR","SAND","SOL","UNI","XLM","XRP","XTZ"]
# 5 و7 و9 ساعات أُضيفت في 2 جانفي 2027: +27% صفقات بنفس الحافّة (+0.070 · PF 1.45)
# ونجاح التحدي 80% ← 88%. القياس لكل فريم (R/شهر): 4س +0.50 · 5س +0.48 · 6س +0.37
# · 7س +0.54 · 8س +0.74 · 9س +0.68 · 12س +0.53. و10س و24س حافّتهما صفر فاستُبعدتا.
TFS=[4,5,6,7,8,9,12]
RMIN,RMAX=0.618,1.13
K,EXT,BE,FAILB,CUT=1.0,2.0,0.8,5,0.5
MINSTOP,WAIT=0.03,40
LAD={4:0.5,5:0.6,6:0.8,7:1.0,8:1.2,9:1.2,12:1.2}
SMTLO=0.5                        # وزن الصفقة اللي ما فيهاش تباعد SMT مع بيتكوين
BRLO=0.5                         # وزن الصفقة في سوق ضيّق الاتّساع
BRCUT,BRWIN=5,3*86400            # اتّساع: إعدادات في 72س عبر العملات (معاير على 24 عملة)
DIVHI=1.5                        # وزن الإعداد ذي التباعد الكلاسيكي
WEAKLO,WEAKCUT=0.5,0.4           # وزن الإعداد بهستوغرام تصحيح ضعيف، وعتبته
BTCREF={}                        # {فريم: {ختم زمني: (قمّة، قاع)}} — مرجع المقارنة
_KC={}                           # ذاكرة الشموع الساعية حتى لا تُجلب العملة مرّتين

def smt_of(sym,T,H,L,iB,up,tfh):
    """تباعد SMT: العملة تخطف سيولة الشمعة السابقة عند B وبيتكوين لا يخطفها."""
    if sym=="BTC" or iB<=0: return 1
    m=BTCREF.get(tfh)
    if not m: return 1
    a=m.get(int(T[iB])); b=m.get(int(T[iB-1]))
    if not a or not b: return 1
    me=(L[iB]<L[iB-1]) if up else (H[iB]>H[iB-1])
    rf=(a[1]<b[1])     if up else (a[0]>b[0])
    return 1 if (me and not rf) else 0

def wgt(tfh,late,sm,br=1,div=0,weak=0):
    return (LAD[tfh]*(0.5 if late else 1.0)*(1.0 if sm else SMTLO)*(1.0 if br else BRLO)
            *(DIVHI if div else 1.0)*(WEAKLO if weak else 1.0))

def div_of(hs,c0,c1,b0,b1,i0,i1,pB,p0,up):
    """تباعد كلاسيكي، وضعف هستوغرام التصحيح مقابل الدفعة. كلاهما معلوم عند c1."""
    hc=min(hs[c0:c1+1]) if up else max(hs[c0:c1+1])
    hb=min(hs[b0:b1+1]) if up else max(hs[b0:b1+1])
    px=(pB<p0) if up else (pB>p0)
    hg=(hc>hb) if up else (hc<hb)
    ih=max(abs(x) for x in hs[i0:i1+1])
    rel=abs(hc)/ih if ih>0 else 1.0
    return (1 if (px and hg) else 0), (1 if rel<WEAKCUT else 0), round(rel,3)

def breadth(sigs,key='armedAt'):
    """اتّساع السوق لكل إعداد 4C: كم إعداد 4C سبقه في 72 ساعة عبر كل العملات.
       يُعَدّ على 4C وحده — كما عُوير في الاختبار الخلفي. إدخال SMT أو CRT في العدّ
       يضخّمه فتموت المصفاة (قياس 1 جانفي: الوسيط 19 والعتبة 5 ⟹ 0% تحتها).
       والعتبة هي وسيط العدّ نفسه، متحرّكة، لا رقم ثابت."""
    base=[x for x in sigs if x.get('kind','4c')=='4c'] or sigs
    a=sorted(int(x[key]) for x in base)
    for x in sigs:
        t=int(x[key])
        x['breadth']=bisect.bisect_left(a,t)-bisect.bisect_left(a,t-BRWIN)
    c=sorted(x['breadth'] for x in base)
    return (c[len(c)//2] if c else BRCUT)
NEED_H=6000                      # ساعة من التاريخ لكل عملة
# كانت 3400: تعطي 283 شمعة على فريم 12 ساعة، وscan_tf يرفض أي سلسلة أقصر من 360
# ⟹ فريم 12 ساعة كان يرجع فارغاً دائماً. 6000 ساعة = 500 شمعة على 12 ساعة.
# تحقّق تفاضلي ضدّ ماسح البحث بمسح كل ساعة: 0% صفقات مفقودة على كل الفريمات.

def get(u,tries=4):
    for t in range(tries):
        try:
            r=urllib.request.Request(u,headers={"User-Agent":"hunter/1.0"})
            with urllib.request.urlopen(r,timeout=30) as f: return json.loads(f.read().decode())
        except Exception:
            if t==tries-1: return None
            time.sleep(1.2*(t+1))

def hourly(sym):
    if sym in _KC: return _KC[sym]
    end=int(time.time()//3600*3600); start=end-NEED_H*3600
    rows={}; t=start
    while t<end:
        d=get(f"https://api.exchange.coinbase.com/products/{sym}-USD/candles?granularity=3600&start={t}&end={min(t+300*3600,end)}")
        if isinstance(d,list):
            for c in d: rows[int(c[0])]=[int(c[0]),float(c[3]),float(c[2]),float(c[1]),float(c[4])]
        t+=300*3600; time.sleep(0.16)
    _KC[sym]=[rows[k] for k in sorted(rows)]
    return _KC[sym]

def build_ref():
    """يبني مرجع بيتكوين لكل فريم — لازم قبل أي مسح."""
    kb=hourly("BTC")
    if len(kb)<400: print("تحذير: مرجع BTC ناقص",len(kb)); return
    for tfh in TFS:
        kk=agg(kb,tfh*3600)
        if kk and kk[-1][0]+tfh*3600>time.time(): kk=kk[:-1]
        BTCREF[tfh]={int(x[0]):(x[2],x[3]) for x in kk}
    print("مرجع BTC:",{t:len(BTCREF.get(t,{})) for t in TFS})

def agg(k,secs):
    out=[];cur=None;b=None
    for t,o,h,l,c in k:
        key=t//secs
        if key!=cur:
            if b: out.append(b)
            cur=key; b=[key*secs,o,h,l,c]
        else:
            b[2]=max(b[2],h); b[3]=min(b[3],l); b[4]=c
    if b: out.append(b)
    return out

def ema(xs,n):
    kk=2/(n+1); o=[xs[0]]
    for x in xs[1:]: o.append(x*kk+o[-1]*(1-kk))
    return o
def hist_of(C):
    m=[a-b for a,b in zip(ema(C,12),ema(C,26))]
    return [a-b for a,b in zip(m,ema(m,9))]
def blocks(hs):
    out=[];s=0
    for i in range(1,len(hs)):
        if (hs[i]>0)!=(hs[i-1]>0): out.append((s,i-1,1 if hs[i-1]>0 else -1)); s=i
    out.append((s,len(hs)-1,1 if hs[-1]>0 else -1)); return out

def scan_tf(sym,k,tfh):
    """يرجع الإعدادات الحيّة: معلّقة أو مفتوحة."""
    if len(k)<360: return []
    T,O,H,L,C=(list(x) for x in zip(*k))
    hs=hist_of(C); bl=blocks(hs); e2=ema(C,200)
    mh=st.median([abs(x) for x in hs if x!=0]) or 1e-12
    out=[]
    for n in range(4,len(bl)-1):
        c0,c1,dc=bl[n]; i0,i1,di=bl[n-1]; b0,b1,_=bl[n-2]
        if len(C)-1-c1>42 or c1+2>=len(C) or c0<250: continue
        up=di>0; d=1 if up else -1
        pA=max(H[i0:i1+1]) if up else min(L[i0:i1+1])
        p0=min(L[b0:b1+1]) if up else max(H[b0:b1+1])
        imp=abs(pA-p0)
        if imp<=0 or c1-c0+1<2: continue
        if not ((hs[c1]>hs[c1-1]) if up else (hs[c1]<hs[c1-1])): continue
        pB=min(L[c0:c1+1]) if up else max(H[c0:c1+1])
        _rb=range(c0,c1+1)
        iB=min(_rb,key=lambda q:L[q]) if up else max(_rb,key=lambda q:H[q])
        sm=smt_of(sym,T,H,L,iB,up,tfh)
        dv,wk,hrel=div_of(hs,c0,c1,b0,b1,i0,i1,pB,p0,up)
        ab=abs(pA-pB)
        if not (RMIN<ab/imp<=RMAX) or ab/pA<MINSTOP: continue
        if (L[c1+1]<=pB) if up else (H[c1+1]>=pB): continue
        if max(abs(x) for x in hs[i0:i1+1])/mh>6.0: continue
        emd=((C[c1]-e2[c1])/e2[c1]*100*d) if e2[c1]>0 else 0.0
        if emd<-8.0: continue
        r1=H[c1]-L[c1]
        clv=(((C[c1]-L[c1]) if up else (H[c1]-C[c1]))/r1) if r1>0 else 0.5
        if clv>0.70: continue
        sl=pA-d*K*ab; tgt=pB+d*EXT*imp
        if (tgt-pA)*d<=0: continue
        armed=T[c1+2]
        fill=None; bars_to_fill=None
        for j in range(c1+2,min(c1+2+WAIT,len(C))):
            if (H[j]>=pA) if up else (L[j]<=pA): fill=T[j]; bars_to_fill=j-c1-2; break
            if (C[j]<p0) if up else (C[j]>p0): break
        left=WAIT-(len(C)-1-(c1+2))
        late=bool(bars_to_fill is not None and bars_to_fill>=12)
        w=wgt(tfh,late,sm,1,dv,wk)
        out.append(dict(id=f"{sym}_{tfh}_{int(armed)}",sym=sym,tf=str(tfh),dir=str(d),kind="4c",
            status=("open" if fill else "pending"),entry=round(pA,8),stop=round(sl,8),
            target=round(tgt,8),p0=round(p0,8),armedAt=int(armed),
            fillAt=(int(fill) if fill else None),barsLeft=(max(0,left) if not fill else None),
            weight=round(w,2),ratio=round(ab/imp,3),smt=sm,late=late,div=dv,weak=wk,hrel=hrel))
    return out

SMTTGT=3.0                       # هدف ماسح SMT بمضاعفات المخاطرة
SMTMINS,SMTMAXS=0.03,0.50        # حدود نسبة الوقف

def smt_tf(sym,k,tfh):
    """ماسح SMT: العملة تخطف سيولتها وبيتكوين لا يخطفها → دخول على كسر القمّة بين القاعين.
       بنية مستقلّة عن MACD 4C: بلا نافذة نسبة ولا مرشّحات الإغلاق والسعة."""
    if len(k)<360 or sym=="BTC": return []
    T,O,H,L,C=(list(x) for x in zip(*k))
    hs=hist_of(C); bl=blocks(hs)
    m=BTCREF.get(tfh)
    if not m: return []
    out=[]
    for n in range(2,len(bl)-1):
        c0,c1,dc=bl[n]; b0,b1,db=bl[n-2]; i0,i1,di=bl[n-1]
        if dc*db<=0 or di*dc>=0 or c0<250: continue
        if len(C)-1-c1>42 or c1+2>=len(C): continue
        up = dc<0; d = 1 if up else -1
        iC=min(range(c0,c1+1),key=lambda q:L[q]) if up else max(range(c0,c1+1),key=lambda q:H[q])
        iB=min(range(b0,b1+1),key=lambda q:L[q]) if up else max(range(b0,b1+1),key=lambda q:H[q])
        pC=L[iC] if up else H[iC]; pP=L[iB] if up else H[iB]
        pA=max(H[i0:i1+1]) if up else min(L[i0:i1+1])
        me=(pC<pP) if up else (pC>pP)
        if not me: continue                       # العملة لم تخطف
        a=m.get(int(T[iC])); b=m.get(int(T[iB]))
        if not a or not b: continue
        rf=(a[1]<b[1]) if up else (a[0]>b[0])
        if rf: continue                           # بيتكوين خطف هو ثاني → لا تباعد
        if (pA-pC)*d<=0: continue
        risk=abs(pA-pC)
        if risk/pA<SMTMINS or risk/pA>SMTMAXS: continue
        tgt=pA+d*SMTTGT*risk
        armed=T[c1+2]; fill=None; btf=None
        for j in range(c1+2,min(c1+2+WAIT,len(C))):
            if (H[j]>=pA) if up else (L[j]<=pA): fill=T[j]; btf=j-c1-2; break
            if (L[j]<pC) if up else (H[j]>pC): break
        left=WAIT-(len(C)-1-(c1+2))
        late=bool(btf is not None and btf>=12)
        out.append(dict(id=f"S{sym}_{tfh}_{int(armed)}",sym=sym,tf=str(tfh),dir=str(d),kind="smt",
            status=("open" if fill else "pending"),entry=round(pA,8),stop=round(pC,8),
            target=round(tgt,8),p0=round(pP,8),armedAt=int(armed),
            fillAt=(int(fill) if fill else None),barsLeft=(max(0,left) if not fill else None),
            weight=round(wgt(tfh,late,1,1),2),ratio=round(risk/pA,3),smt=1,late=late,div=0,weak=0,hrel=1.0))
    return out

CRT_ON=False      # CRT مطفأة نهائياً: سعر الدخول (منتصف شمعة السويب) لا يُعرف
                  # إلا بعد إغلاقها، و76% من الملء كان يقع داخلها ⟹ نظر-للأمام.
                  # بالتصحيح السببي: R -0.23 إلى -0.25 · PF 0.37-0.39
NC_ON=False       # 42 أداة غير كريبتو: كانت CRT وحدها ⟹ مطفأة
CRTHTF=4                         # فريم إعداد CRT بالساعات
CRTTGT=1.618                     # الهدف بمضاعفات الساق (الصفر عند قاع السويب)
# الدخول عند منتصف شمعة السويب لا عند ارتداد 0.5 من الساق: يعطي 4.5 ضعف الصفقات
# بنفس الحافة (+0.096/+0.096/+0.093 في المجموعات الثلاث) ومجال ثقة أضيق ثلاث مرّات
CRTRRMAX=1.0                     # تُرفَض الصفقة إذا كانت نسبة العائد/المخاطرة ≥ 1.0
# مقلوب الحدس وقد تحقّقنا منه: النسبة <1.0 تعطي +0.149/+0.148/+0.152 عبر المجموعات
# الثلاث، والنسبة ≥1.0 تعطي −0.007. الهدف القريب يُصاب كثيراً، والبعيد يتحلّل.
CRTMINS,CRTMAXS=0.01,0.40        # حدود نسبة الوقف — معايرة على تقلّب الكريبتو
CRTMAXW=48                       # أقصى انتظار للارتداد بالساعات

# ——— أدوات غير الكريبتو من FTMO، تُجلب من Yahoo ———
# (الرمز عند FTMO): (رمز Yahoo, الفئة)
NONCRYPTO={
 "EURUSD":("EURUSD=X","fx"), "GBPUSD":("GBPUSD=X","fx"), "USDJPY":("USDJPY=X","fx"),
 "USDCHF":("USDCHF=X","fx"), "USDCAD":("USDCAD=X","fx"), "AUDUSD":("AUDUSD=X","fx"),
 "XAUUSD":("GC=F","metals"), "XAGUSD":("SI=F","metals"),
 "XPTUSD":("PL=F","metals"), "XCUUSD":("HG=F","metals"),
 "US500":("^GSPC","indices"), "US100":("^NDX","indices"), "US30":("^DJI","indices"),
 "US2000":("^RUT","indices"), "GER40":("^GDAXI","indices"),
 "UK100":("^FTSE","indices"), "JP225":("^N225","indices"),
 "USOIL":("CL=F","energy"), "UKOIL":("BZ=F","energy"), "NATGAS":("NG=F","energy"),
 # أزواج متقاطعة — تكلفتها محقَّقة من صور MT5 (EURCHF و GBPJPY): عمولة 2.5$/لوت ذهاباً
 # وإياباً ≈ 0.48 نقطة، وسواب الشراء موجب (+0.36% و+0.43%/سنة) لأنّ CRT شراء فقط.
 # تُنمذَج بفرق 1.8 نقطة وحمل صفر — متحفّظ، والحمل الحقيقي لصالحنا.
 "EURJPY":("EURJPY=X","cross"), "GBPJPY":("GBPJPY=X","cross"), "EURGBP":("EURGBP=X","cross"),
 "AUDJPY":("AUDJPY=X","cross"), "CHFJPY":("CHFJPY=X","cross"), "CADJPY":("CADJPY=X","cross"),
 "NZDJPY":("NZDJPY=X","cross"), "EURAUD":("EURAUD=X","cross"), "EURCHF":("EURCHF=X","cross"),
 "EURCAD":("EURCAD=X","cross"), "EURNZD":("EURNZD=X","cross"), "GBPAUD":("GBPAUD=X","cross"),
 "GBPCAD":("GBPCAD=X","cross"), "GBPCHF":("GBPCHF=X","cross"), "GBPNZD":("GBPNZD=X","cross"),
 "AUDCAD":("AUDCAD=X","cross"), "AUDCHF":("AUDCHF=X","cross"), "AUDNZD":("AUDNZD=X","cross"),
 "NZDUSD":("NZDUSD=X","cross"), "NZDCAD":("NZDCAD=X","cross"), "NZDCHF":("NZDCHF=X","cross"),
 "CADCHF":("CADCHF=X","cross"),
}
# حدود نسبة الوقف معايَرة بالتقلّب: نفس نسبة الكريبتو (0.534× و21.4× للمدى الوسيط لشمعة 4س)
# لأنّ فلتراً معايراً على تقلّب سوق يصير تحيّزاً صامتاً في سوق آخر — مدى الفوركس تُسع مدى الكريبتو
# التكاليف محقَّقة من صور مواصفات MT5 على حساب FTMO، لا مقدَّرة:
#   الكريبتو : سواب بالنسبة −30%/سنة في الاتجاهين · عمولة 0.0325%/جهة
#   EURUSD   : سواب بالنقاط −9.21 ≈ −2.9%/سنة · عمولة 2.5$/لوت
#   XAUUSD   : −71.24 نقطة ≈ −7.36%/سنة · عمولة 0.0007% = 0.14 نقطة
#   XAGUSD   : −12.59 نقطة ≈ −11.33%/سنة   (المتوسط للمعادن: −9.3%)
#   US500    : −176.8 نقطة ≈ −8.73%/سنة · عمولة صفر
#   JP225    : −880.33 نقطة ≈ −5.26%/سنة   (المتوسط للمؤشّرات: −7.0%)
#   USOIL    : +12.5 نقطة ≈ +5.92%/سنة — موجب، تقبضه · عمولة صفر
#   المتقاطعة: EURCHF +0.36%/سنة · GBPJPY +0.43%/سنة — موجبة للشراء
# السواب لا يكاد يؤثّر لأنّ مدّة الحمل قصيرة؛ الحاسم هو العمولة والفرق.
CLS={"crypto":(0.0100,0.400,6.5,30.0), "fx":(0.00111,0.0446,0.6,2.9),
     "metals":(0.00495,0.198,0.14,9.3), "indices":(0.00250,0.100,0.10,7.0),
     "energy":(0.00688,0.276,0.10,-5.9), "cross":(0.00131,0.0523,1.8,0.0)}   # (أدنى وقف، أقصى وقف، عمولة بنقاط، تمويل %/سنة)

def yahoo(tick):
    """شمعات ساعية من Yahoo — 730 يوماً في طلب واحد، بلا مفتاح."""
    if tick in _KC: return _KC[tick]
    try:
        r=urllib.request.Request(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(tick)}?interval=1h&range=730d",
            headers={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                                  "(KHTML, like Gecko) Chrome/120.0 Safari/537.36","Accept":"application/json"})
        with urllib.request.urlopen(r,timeout=40) as f: d=json.loads(f.read().decode())
        res=d["chart"]["result"][0]; ts=res["timestamp"]; q=res["indicators"]["quote"][0]
        out=[]
        for i,t in enumerate(ts):
            o,h,l,c=q["open"][i],q["high"][i],q["low"][i],q["close"][i]
            if None in (o,h,l,c): continue               # Yahoo يرجع فجوات فارغة
            out.append([int(t)//3600*3600,float(o),float(h),float(l),float(c)])
        out.sort(key=lambda x:x[0])
        _KC[tick]=out; return out
    except Exception as e:
        print("فشل جلب",tick,e); _KC[tick]=[]; return []

MINCACHE="mincache.json"
def _mc_load():
    try:
        with open(MINCACHE) as f: return json.load(f)
    except Exception: return {}
def _mc_save(d):
    try:
        with open(MINCACHE,"w") as f: json.dump(d,f)
    except Exception: pass
MC=_mc_load()

def resolve_hour(sym,t_hour,fill,tgt,sl,up=True):
    """يحسم ساعة الدخول بشموع الدقيقة: أيّهما أوّل، الدخول أم الهدف، ثمّ الهدف أم الوقف؟

    بيانات OHLC الساعية لا تحمل ترتيب القمّة والقاع داخل الشمعة. بدونها كان
    الباك تست يملأ عند طرف ويخرج عند الطرف المقابل في نفس الشمعة — وهو ما
    رفع حافّة CRT من صفر إلى +0.15 وهماً. القياس على 6,341 إعداداً ببيانات
    الدقيقة: 46% منها السعرُ بلغ الهدف قبل أن يرجع لمستوى الدخول، فلا صفقة.

    ترجع: tgt · sl · nofill · none (لم يُحسم داخل الساعة) · err
    """
    key=f"{sym}|{int(t_hour)}|{round(float(fill),10)}"
    if key in MC: return MC[key]
    a=dt.datetime.fromtimestamp(int(t_hour),dt.timezone.utc).replace(tzinfo=None).isoformat()
    b=dt.datetime.fromtimestamp(int(t_hour)+3600,dt.timezone.utc).replace(tzinfo=None).isoformat()
    url=f"https://api.exchange.coinbase.com/products/{sym}-USD/candles?granularity=60&start={a}&end={b}"
    try:
        req=urllib.request.Request(url,headers={"User-Agent":"hunter/1.0"})
        with urllib.request.urlopen(req,timeout=25) as r: d=json.load(r)
        if not isinstance(d,list) or not d: raise ValueError("فارغ")
        mins=sorted(((int(x[0]),x[3],x[2],x[1],x[4]) for x in d),key=lambda z:z[0])
    except Exception:
        MC[key]="err"; return "err"
    filled=False; res="none"
    for _,o,h,l,c in mins:
        if not filled:
            tg=(h>=tgt) if up else (l<=tgt)
            fl=(l<=fill) if up else (h>=fill)
            if tg and not fl: res="nofill"; break
            if fl: filled=True
            if not filled: continue
        hs=(l<=sl) if up else (h>=sl)
        ht=(h>=tgt) if up else (l<=tgt)
        if hs and ht: res="none"; break
        if hs: res="sl"; break
        if ht: res="tgt"; break
    MC[key]=res
    time.sleep(0.12)
    return res

def crt_tf(sym,k,cls="crypto"):
    """CRT شراء فقط · شمعة 4س بيعية تغلق بيعية ولها ذيل سفلي → نرسم خطاً عند إغلاقها
       → الشمعة التالية تخطف الذيل ثم تغلق ساعةٌ فوق مستوى الإغلاق → دخول على ارتداد 0.5
       الصفر عند قاع السويب · الهدف 1.618 · جهة البيع تسقط في التحقّق فلا تُمسح."""
    if len(k)<1500: return []
    hT=[int(x[0]) for x in k]; hH=[x[2] for x in k]; hL=[x[3] for x in k]; hC=[x[4] for x in k]
    big=agg(k,CRTHTF*3600)
    if big and big[-1][0]+CRTHTF*3600>time.time(): big=big[:-1]
    if len(big)<60: return []
    bT=[int(x[0]) for x in big]; bO=[x[1] for x in big]
    bH=[x[2] for x in big]; bL=[x[3] for x in big]; bC=[x[4] for x in big]
    out=[]
    for i in range(1,len(big)-1):
        if not (bC[i]<bO[i] and bL[i]<min(bO[i],bC[i])): continue   # بيعية بذيل سفلي
        lvl=bC[i]; lowA=bL[i]
        j=i+1
        if not bL[j]<lowA: continue                                  # التالية تخطف الذيل
        t0,t1=bT[j],bT[j]+CRTHTF*3600
        a=bisect.bisect_left(hT,t0); b=bisect.bisect_left(hT,t1)
        if b-a<3: continue
        swept=False; kk=None
        for q in range(a,b):                                         # أوّل ساعة تغلق فوق المستوى بعد السويب
            if hL[q]<lowA: swept=True
            if swept and hC[q]>lvl: kk=q; break
        if kk is None: continue
        lo=min(hL[a:kk+1]); leg=lvl-lo                               # الصفر عند قاع السويب
        if leg<=0: continue
        tgt=lo+CRTTGT*leg; ent=(bH[j]+bL[j])/2.0; sl=lo              # الدخول: منتصف شمعة السويب
        risk=ent-sl
        mns,mxs=CLS[cls][0],CLS[cls][1]
        if risk<=0 or risk/ent<mns or risk/ent>mxs or tgt<=ent: continue
        if (tgt-ent)/risk>=CRTRRMAX: continue        # الهدف البعيد نادراً ما يُصاب فتتحلّل الصفقة
        fill=None
        for q in range(kk+1,min(kk+1+CRTMAXW,len(hC))):
            if hL[q]<=ent: fill=hT[q]; break
            if hH[q]>=tgt: break   # الهدف بُلغ قبل الدخول: الفرصة انتهت                                     # فات الهدف قبل الارتداد
        left=CRTMAXW-(len(hC)-1-kk)
        out.append(dict(id=f"C{sym}_{CRTHTF}_{int(hT[kk])}",sym=sym,tf=str(CRTHTF),dir="1",kind="crt",
            status=("open" if fill else "pending"),entry=round(ent,8),stop=round(sl,8),
            target=round(tgt,8),p0=round(lvl,8),armedAt=int(hT[kk]),
            fillAt=(int(fill) if fill else None),barsLeft=(max(0,left) if not fill else None),
            weight=round(LAD[CRTHTF],2),ratio=round(risk/ent,3),smt=1,late=False,div=0,weak=0,hrel=1.0))
    return out

def main():
    series={}; sigs=[]
    build_ref()
    for sym in COINS:
        k=hourly(sym)
        if len(k)<400: print("تخطّي",sym,len(k)); continue
        got=[]
        for tfh in TFS:
            kk=agg(k,tfh*3600)
            if kk and kk[-1][0]+tfh*3600>time.time(): kk=kk[:-1]   # الشمعة الجارية غير مكتملة
            s=scan_tf(sym,kk,tfh)+smt_tf(sym,kk,tfh)
            if s:
                got+=s
                series[f"{sym}_{tfh}"]={"key":f"{sym}_{tfh}","sym":sym,"tf":tfh,
                    "candles":[[int(x[0]),round(x[1],8),round(x[2],8),round(x[3],8),round(x[4],8)] for x in kk[-60:]],
                    "last":round(kk[-1][4],8)}
        # CRT مطفأة: حافّتها السببية +0.003 إلى -0.004 (كانت +0.154 بعلّة نظر-للأمام:
        # 72% من صفقاتها كانت تُحلّ داخل شمعة الدخول، والـOHLC لا يحمل ترتيب القمّة والقاع).
        c=crt_tf(sym,k) if CRT_ON else []
        if c:
            got+=c
            if f"{sym}_{CRTHTF}" not in series:
                kk=agg(k,CRTHTF*3600)
                if kk and kk[-1][0]+CRTHTF*3600>time.time(): kk=kk[:-1]
                if kk: series[f"{sym}_{CRTHTF}"]={"key":f"{sym}_{CRTHTF}","sym":sym,"tf":CRTHTF,
                    "candles":[[int(x[0]),round(x[1],8),round(x[2],8),round(x[3],8),round(x[4],8)] for x in kk[-60:]],
                    "last":round(kk[-1][4],8)}
        sigs+=got
        print(f"{sym}: {len(got)} إشارة")
    # الأدوات الـ42 مطفأة: كانت تُمسح بـCRT وحدها (باطلة)، و4C عليها خاسرة
    # (-0.039 · PF 0.79) حتى بحدود وقف معايَرة حسب تقلّب كل فئة.
    for nm,(tick,cls) in (NONCRYPTO.items() if NC_ON else ()):
        kk=yahoo(tick)
        if len(kk)<1500: print("تخطّي",nm,len(kk)); continue
        c=crt_tf(nm,kk,cls)
        if c:
            sigs+=c
            bb=agg(kk,CRTHTF*3600)
            if bb and bb[-1][0]+CRTHTF*3600>time.time(): bb=bb[:-1]
            if bb: series[f"{nm}_{CRTHTF}"]={"key":f"{nm}_{CRTHTF}","sym":nm,"tf":CRTHTF,
                "candles":[[int(x[0]),round(x[1],8),round(x[2],8),round(x[3],8),round(x[4],8)] for x in bb[-60:]],
                "last":round(bb[-1][4],8)}
        print(f"{nm}: {len(c)} إشارة")
        time.sleep(0.3)
    cut=breadth(sigs)                               # الاتّساع يحتاج كل الإعدادات، فيُحسب هنا
    for x in sigs:
        if x.get('kind')=="crt": continue           # وزن CRT ثابت كما تحقّقنا منه — لا تُطبَّق عليه عوامل 4C
        x['weight']=round(wgt(int(x['tf']),x['late'],x['smt'],1 if x['breadth']>=cut else 0,x['div'],x['weak']),2)
    nlo=sum(1 for x in sigs if x.get('kind','4c')=='4c' and x['breadth']<cut)
    n4=sum(1 for x in sigs if x.get('kind','4c')=='4c')
    print(f"اتّساع: عتبة متحرّكة {cut} · {nlo}/{n4} من إعدادات 4C في سوق ضيّق ({100*nlo/max(n4,1):.0f}%)")
    now=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    json.dump({"updated":now,"series":series},open("market.json","w"),separators=(",",":"))
    json.dump({"updated":now,"signals":sigs},open("signals.json","w"),ensure_ascii=False,indent=1)
    print(f"\n{len(sigs)} إشارة · {len(series)} سلسلة · {now}")

if __name__=="__main__": main()
