# -*- coding: utf-8 -*-
"""HUNTER — محاكاة تحدي FTMO على البيانات الحيّة.
تخدم كل ساعة: تعيد بناء كل صفقة من تاريخ البداية، وتحسب منحنى الرصيد ساعة بساعة
بما فيه العائم، وتطبّق قاعدتَي FTMO: 5% يومي على العائم + 10% ثابت."""
import json,time,statistics as st,datetime as dt
import scan as S

CFG=json.load(open("config.json"))
START=dt.datetime.strptime(CFG["start"],"%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp()
ACC=float(CFG["account"]); RISK=float(CFG["risk_pct"])/100.0
PHASE=int(CFG["phase"]); TGT=ACC*(1.10 if PHASE==1 else 1.05)
FLOOR=ACC*0.90; DAYCAP=ACC*0.05
EXPCAP=float(CFG.get("exposure_cap_pct",10.0))/100.0   # سقف إجمالي المخاطر المفتوحة معاً
BE_R,FAILB,CUT=0.8,5,0.5

def setups(sym,k,tfh):
    """كل الإعدادات من تاريخ البداية، بدورة حياة كاملة ومسار العائم."""
    if len(k)<360: return []
    T,O,H,L,C=(list(x) for x in zip(*k))
    hs=S.hist_of(C); bl=S.blocks(hs); e2=S.ema(C,200)
    mh=st.median([abs(x) for x in hs if x!=0]) or 1e-12
    out=[]
    for n in range(4,len(bl)):
        c0,c1,dc=bl[n]; i0,i1,di=bl[n-1]; b0,b1,_=bl[n-2]
        if c1+2>=len(C) or c0<250: continue
        if T[c1+2]<START: continue
        up=di>0; d=1 if up else -1
        pA=max(H[i0:i1+1]) if up else min(L[i0:i1+1])
        p0=min(L[b0:b1+1]) if up else max(H[b0:b1+1])
        imp=abs(pA-p0)
        if imp<=0 or c1-c0+1<2: continue
        if not ((hs[c1]>hs[c1-1]) if up else (hs[c1]<hs[c1-1])): continue
        pB=min(L[c0:c1+1]) if up else max(H[c0:c1+1])
        _rb=range(c0,c1+1)
        iB=min(_rb,key=lambda q:L[q]) if up else max(_rb,key=lambda q:H[q])
        sm=S.smt_of(sym,T,H,L,iB,up,tfh)
        dv,wk,hrel=S.div_of(hs,c0,c1,b0,b1,i0,i1,pB,p0,up)
        ab=abs(pA-pB)
        if not (S.RMIN<ab/imp<=S.RMAX) or ab/pA<S.MINSTOP: continue
        if (L[c1+1]<=pB) if up else (H[c1+1]>=pB): continue
        if max(abs(x) for x in hs[i0:i1+1])/mh>6.0: continue
        emd=((C[c1]-e2[c1])/e2[c1]*100*d) if e2[c1]>0 else 0.0
        if emd<-8.0: continue
        r1=H[c1]-L[c1]
        clv=(((C[c1]-L[c1]) if up else (H[c1]-C[c1]))/r1) if r1>0 else 0.5
        if clv>0.70: continue
        sl0=pA-d*ab; tgt=pB+d*2.0*imp
        if (tgt-pA)*d<=0: continue
        j=None
        for q in range(c1+2,min(c1+2+S.WAIT,len(C))):
            if (H[q]>=pA) if up else (L[q]<=pA): j=q; break
            if (C[q]<p0) if up else (C[q]>p0): break
        late=bool(j is not None and j-c1-2>=12)
        w=S.wgt(tfh,late,sm,1,dv,wk)
        rec=dict(id=f"{sym}_{tfh}_{int(T[c1+2])}",sym=sym,tf=tfh,dir=d,weight=round(w,2),
                 entry=pA,stop=sl0,target=tgt,p0=p0,armed=int(T[c1+2]),
                 fill=None,exit=None,why=None,R=None,path=[],smt=sm,late=late,div=dv,weak=wk)
        if j is None: out.append(rec); continue
        fill=pA; risk=abs(fill-sl0); rec["fill"]=int(T[j])
        if risk<=0: continue
        sl=sl0; peak=fill; got=None; m=j
        for m in range(j,min(j+200,len(C))):
            worst=((L[m] if up else H[m])-fill)*d/risk
            rec["path"].append([int(T[m]),round(worst,4)])
            if (L[m]<=sl) if up else (H[m]>=sl):
                got=sl; rec["why"]=("تعادل" if abs(sl-fill)<1e-12 else "وقف"); break
            if (H[m]>=tgt) if up else (L[m]<=tgt): got=tgt; rec["why"]="هدف"; break
            if j<m<=j+FAILB and ((C[m]<pA) if up else (C[m]>pA)): got=C[m]; rec["why"]="فشل5"; break
            pf=H[m] if up else L[m]
            if (pf>peak) if up else (pf<peak): peak=pf
            if (peak-fill)*d>=BE_R*risk and ((fill>sl) if up else (fill<sl)): sl=fill
            r2=abs(peak-p0); bk=(peak-L[m]) if up else (H[m]-peak)
            if r2>0 and bk>=CUT*r2 and m>j: got=C[m]; rec["why"]="قطع"; break
        if got is not None:
            cost=(6.5/1e4)*fill+(30.0/360/100)*fill*((m-j)*tfh/24)
            rec["R"]=round(((got-fill)*d-cost)/risk,4); rec["exit"]=int(T[m])
        out.append(rec)
    return out

def cet_day(ts): return dt.datetime.utcfromtimestamp(ts-(-3600)).strftime("%Y-%m-%d")

def smt_setups(sym,k,tfh):
    """إعدادات ماسح SMT بدورة حياة كاملة — بنية مستقلّة عن MACD 4C."""
    if len(k)<360 or sym=="BTC": return []
    T,O,H,L,C=(list(x) for x in zip(*k))
    hs=S.hist_of(C); bl=S.blocks(hs)
    m=S.BTCREF.get(tfh)
    if not m: return []
    out=[]
    for n in range(2,len(bl)):
        c0,c1,dc=bl[n]; b0,b1,db=bl[n-2]; i0,i1,di=bl[n-1]
        if dc*db<=0 or di*dc>=0 or c0<250 or c1+2>=len(C): continue
        if T[c1+2]<START: continue
        up=dc<0; d=1 if up else -1
        iC=min(range(c0,c1+1),key=lambda q:L[q]) if up else max(range(c0,c1+1),key=lambda q:H[q])
        iB=min(range(b0,b1+1),key=lambda q:L[q]) if up else max(range(b0,b1+1),key=lambda q:H[q])
        pC=L[iC] if up else H[iC]; pP=L[iB] if up else H[iB]
        pA=max(H[i0:i1+1]) if up else min(L[i0:i1+1])
        if not ((pC<pP) if up else (pC>pP)): continue
        a=m.get(int(T[iC])); b=m.get(int(T[iB]))
        if not a or not b: continue
        if ((a[1]<b[1]) if up else (a[0]>b[0])): continue
        if (pA-pC)*d<=0: continue
        risk0=abs(pA-pC)
        if risk0/pA<S.SMTMINS or risk0/pA>S.SMTMAXS: continue
        tgt=pA+d*S.SMTTGT*risk0
        j=None
        for q in range(c1+2,min(c1+2+S.WAIT,len(C))):
            if (H[q]>=pA) if up else (L[q]<=pA): j=q; break
            if (L[q]<pC) if up else (H[q]>pC): break
        late=bool(j is not None and j-c1-2>=12)
        rec=dict(id=f"S{sym}_{tfh}_{int(T[c1+2])}",sym=sym,tf=tfh,dir=d,kind="smt",
                 weight=round(S.wgt(tfh,late,1,1),2),
                 entry=pA,stop=pC,target=tgt,p0=pP,armed=int(T[c1+2]),
                 fill=None,exit=None,why=None,R=None,path=[],smt=1,late=late,div=0,weak=0)
        if j is None: out.append(rec); continue
        fill=pA; risk=abs(fill-pC); rec["fill"]=int(T[j])
        if risk<=0: continue
        sl=pC; peak=fill; got=None; mm=j
        for mm in range(j,min(j+200,len(C))):
            rec["path"].append([int(T[mm]),round(((L[mm] if up else H[mm])-fill)*d/risk,4)])
            if (L[mm]<=sl) if up else (H[mm]>=sl):
                got=sl; rec["why"]=("تعادل" if abs(sl-fill)<1e-12 else "وقف"); break
            if (H[mm]>=tgt) if up else (L[mm]<=tgt): got=tgt; rec["why"]="هدف"; break
            if j<mm<=j+FAILB and ((C[mm]<pA) if up else (C[mm]>pA)): got=C[mm]; rec["why"]="فشل5"; break
            pf=H[mm] if up else L[mm]
            if (pf>peak) if up else (pf<peak): peak=pf
            if (peak-fill)*d>=BE_R*risk and ((fill>sl) if up else (fill<sl)): sl=fill
            r2=abs(peak-pC); bk=(peak-L[mm]) if up else (H[mm]-peak)
            if r2>0 and bk>=CUT*r2 and mm>j: got=C[mm]; rec["why"]="قطع"; break
        if got is not None:
            cost=(6.5/1e4)*fill+(30.0/360/100)*fill*((mm-j)*tfh/24)
            rec["R"]=round(((got-fill)*d-cost)/risk,4); rec["exit"]=int(T[mm])
        out.append(rec)
    return out

def crt_setups(sym,k,cls="crypto"):
    """CRT شراء على 4 ساعات بتأكيد الساعة — نفس منطق scan.crt_tf مع محاكاة الخروج.
       يعمل على الشمعات الساعية مباشرةً ويجمّع 4س داخلياً."""
    import bisect as _bi
    if len(k)<1500: return []
    hT=[int(x[0]) for x in k]; hH=[x[2] for x in k]; hL=[x[3] for x in k]; hC=[x[4] for x in k]
    big=S.agg(k,S.CRTHTF*3600)
    if big and big[-1][0]+S.CRTHTF*3600>time.time(): big=big[:-1]
    if len(big)<60: return []
    bT=[int(x[0]) for x in big]; bO=[x[1] for x in big]
    bH=[x[2] for x in big]; bL=[x[3] for x in big]; bC=[x[4] for x in big]
    out=[]
    for i in range(1,len(big)-1):
        if not (bC[i]<bO[i] and bL[i]<min(bO[i],bC[i])): continue
        lvl=bC[i]; lowA=bL[i]; j=i+1
        if not bL[j]<lowA: continue
        t0,t1=bT[j],bT[j]+S.CRTHTF*3600
        a=_bi.bisect_left(hT,t0); b=_bi.bisect_left(hT,t1)
        if b-a<3: continue
        swept=False; kk=None
        for q in range(a,b):
            if hL[q]<lowA: swept=True
            if swept and hC[q]>lvl: kk=q; break
        if kk is None: continue
        lo=min(hL[a:kk+1]); leg=lvl-lo
        if leg<=0: continue
        tgt=lo+S.CRTTGT*leg; ent=(bH[j]+bL[j])/2.0; sl0=lo; risk=ent-sl0   # الدخول: منتصف شمعة السويب
        mns,mxs,fee,fund=S.CLS[cls]
        if risk<=0 or risk/ent<mns or risk/ent>mxs or tgt<=ent: continue
        if (tgt-ent)/risk>=S.CRTRRMAX: continue      # الهدف البعيد نادراً ما يُصاب
        if hT[kk]<START: continue
        rec=dict(id=f"C{sym}_{S.CRTHTF}_{int(hT[kk])}",sym=sym,tf=S.CRTHTF,dir=1,kind="crt",
                 weight=round(S.LAD[S.CRTHTF],2),
                 entry=ent,stop=sl0,target=tgt,p0=lvl,armed=int(hT[kk]),
                 fill=None,exit=None,why=None,R=None,path=[],smt=1,late=False,div=0,weak=0)
        e=None
        for q in range(kk+1,min(kk+1+S.CRTMAXW,len(hC))):
            if hL[q]<=ent: e=q; break
            if hH[q]>=tgt: break          # الهدف بُلغ قبل الدخول: الفرصة انتهت
        if e is None: out.append(rec); continue

        # شمعة الدخول تغطّي الهدف أيضاً ⟹ ترتيب القاع والقمّة داخلها مجهول
        # بالبيانات الساعية. يُحسم بشموع الدقيقة. القياس على 6,341 إعداداً:
        # 46% منها السعر بلغ الهدف قبل أن يرجع لمستوى الدخول ⟹ لا صفقة.
        no_tgt_on_entry=False
        if hH[e]>=tgt:
            rr=S.resolve_hour(sym,int(hT[e]),ent,tgt,sl0,True)
            if rr=="nofill":
                rec["why"]="ما تنفّذتش"; out.append(rec); continue
            if rr in ("tgt","sl"):
                got=tgt if rr=="tgt" else sl0
                cost=(fee/1e4)*ent
                rec["fill"]=int(hT[e]); rec["exit"]=int(hT[e])+3600
                rec["why"]="هدف" if rr=="tgt" else "وقف"
                rec["R"]=round(((got-ent)-cost)/risk,4)
                rec["path"]=[[int(hT[e]),round((hL[e]-ent)/risk,4)]]
                out.append(rec); continue
            no_tgt_on_entry=True          # none أو err: المعالجة المحافظة

        rec["fill"]=int(hT[e])
        fill=ent; sl=sl0; peak=fill; got=None; m=e
        for m in range(e,min(e+24*20,len(hC))):
            rec["path"].append([int(hT[m]),round((hL[m]-fill)/risk,4)])
            if hL[m]<=sl: got=sl; rec["why"]=("تعادل" if abs(sl-fill)<1e-12 else "وقف"); break
            if hH[m]>=tgt and not (no_tgt_on_entry and m==e): got=tgt; rec["why"]="هدف"; break
            if hH[m]>peak: peak=hH[m]
            if (peak-fill)>=BE_R*risk and fill>sl: sl=fill
            r2=abs(peak-lo); bk=peak-hL[m]
            if r2>0 and bk>=CUT*r2 and m>e: got=hC[m]; rec["why"]="قطع"; break
        if got is not None:
            cost=(fee/1e4)*fill+(fund/360/100)*fill*((m-e)/24)
            rec["R"]=round(((got-fill)-cost)/risk,4); rec["exit"]=int(hT[m])
        out.append(rec)
    return out

def main():
    all_tr=[]; last_price={}
    S.build_ref()
    for sym in S.COINS:
        k=S.hourly(sym)
        if len(k)<400: continue
        last_price[sym]=k[-1][4]
        for tfh in S.TFS:
            kk=S.agg(k,tfh*3600)
            if kk and kk[-1][0]+tfh*3600>time.time(): kk=kk[:-1]
            all_tr+=setups(sym,kk,tfh)+smt_setups(sym,kk,tfh)
        # CRT والأدوات الـ42 مطفأتان (انظر scan.py): حافّة CRT السببية صفر،
        # و4C على غير الكريبتو خاسرة. المفتاحان في scan.py باش يبقى المصدر واحداً.
        if S.CRT_ON: all_tr+=crt_setups(sym,k)
    for nm,(tick,cls) in (S.NONCRYPTO.items() if S.NC_ON else ()):
        kk=S.yahoo(tick)
        if len(kk)>=1500:
            last_price[nm]=kk[-1][4]; all_tr+=crt_setups(nm,kk,cls)
    all_tr.sort(key=lambda x:x["armed"])
    cut=S.breadth(all_tr,"armed")                   # الاتّساع يُعَدّ على 4C وحده، وعتبته وسيطه
    for t in all_tr:
        if t.get("kind")=="crt": continue           # وزن CRT ثابت كما تحقّقنا منه
        t["weight"]=round(S.wgt(t["tf"],t["late"],t["smt"],1 if t["breadth"]>=cut else 0,t["div"],t["weak"]),2)
    # ---- سقف التعرّض: تُتخطّى الصفقة إذا كان إجمالي المخاطر المفتوحة + مخاطرتها يتجاوز السقف ----
    # قرار سببي: يُتّخذ لحظة التعبئة بما هو معلوم عندها فقط. نفس منطق المحاكاة الخلفية.
    for t in all_tr: t["capped"]=False
    live=[]                                              # [(وقت الخروج, الوزن), ...]
    for t in sorted((x for x in all_tr if x["fill"] is not None),key=lambda x:x["fill"]):
        ft=t["fill"]
        live=[o for o in live if o[0]>ft]                # أزِل ما أُغلق قبل هذه اللحظة
        want=t["weight"]*RISK
        if sum(o[1] for o in live)*RISK+want>EXPCAP+1e-12:
            t["capped"]=True                             # تُتخطّى: لا تدخل الحساب
        else:
            live.append((t["exit"] if t["exit"] else float("inf"),t["weight"]))
    # ---- منحنى الرصيد ساعة بساعة ----
    pts={}
    for t in all_tr:
        if t["fill"] is None or t["capped"]: continue
        dollars=ACC*RISK*t["weight"]
        for ts,worst in t["path"]:
            pts.setdefault(ts,{"fl":0.0,"rz":0.0})["fl"]+=worst*dollars
        if t["R"] is not None:
            pts.setdefault(t["exit"],{"fl":0.0,"rz":0.0})["rz"]+=t["R"]*dollars
    bal=ACC; days={}; eq_min=ACC; breach_floor=None; breach_day=None; hit_target=None
    for ts in sorted(pts):
        v=pts[ts]
        eq=bal+v["fl"]
        d=cet_day(ts)
        if d not in days: days[d]={"open":round(bal,2),"min":eq,"max":eq,"close":None}
        days[d]["min"]=min(days[d]["min"],eq); days[d]["max"]=max(days[d]["max"],eq)
        if eq<=FLOOR and not breach_floor: breach_floor=d
        if days[d]["open"]-eq>=DAYCAP and not breach_day: breach_day=d
        bal+=v["rz"]
        days[d]["close"]=round(bal,2)
        eq_min=min(eq_min,eq)
        if bal>=TGT and not hit_target: hit_target=d
    closed=[t for t in all_tr if t["R"] is not None and not t["capped"]]
    openx=[t for t in all_tr if t["fill"] and t["R"] is None and not t["capped"]]
    pend=[t for t in all_tr if not t["fill"]]
    capped=[t for t in all_tr if t["capped"]]
    wins=[t for t in closed if t["R"]>0]
    verdict=("نجح" if hit_target else ("خُرقت الأرضية" if breach_floor else
             ("خُرق الحدّ اليومي" if breach_day else "يخدم")))
    out=dict(updated=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        start=CFG["start"],account=ACC,phase=PHASE,risk_pct=CFG["risk_pct"],
        target=round(TGT,2),floor=round(FLOOR,2),day_cap=round(DAYCAP,2),
        balance=round(bal,2),min_equity=round(eq_min,2),
        max_dd=round(ACC-eq_min,2),max_dd_pct=round(100*(ACC-eq_min)/ACC,2),
        verdict=verdict,hit_target=hit_target,breach_floor=breach_floor,breach_day=breach_day,
        n_total=len(all_tr),n_closed=len(closed),n_open=len(openx),n_pending=len(pend),
        exposure_cap_pct=round(100*EXPCAP,2),n_capped=len(capped),
        open_exposure_pct=round(100*RISK*sum(t["weight"] for t in openx),2),
        win_rate=(round(100*len(wins)/len(closed),1) if closed else None),
        days=days,
        trades=[{kk:vv for kk,vv in t.items() if kk!="path"} for t in all_tr])
    json.dump(out,open("journal.json","w"),ensure_ascii=False,indent=1)
    print(f"المحاكاة: {verdict} · رصيد {bal:,.0f} · أقصى تراجع {out['max_dd_pct']}% · "
          f"{len(closed)} مغلقة ({out['win_rate']}% فوز) · {len(openx)} مفتوحة · {len(days)} يوم")
    print(f"سقف التعرّض {100*EXPCAP:.0f}% · تُخطّيت {len(capped)} صفقة · "
          f"التعرّض المفتوح الآن {out['open_exposure_pct']}%")

if __name__=="__main__": main()
