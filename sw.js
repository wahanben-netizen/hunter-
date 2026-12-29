// v3 — الشبكة أوّلاً للصفحة والبيانات، الذاكرة للأيقونات وللطوارئ.
const V="hunter-v3";
const ICONS=["./icon-192.png","./icon-512.png","./icon-180.png","./manifest.webmanifest"];
self.addEventListener("install",e=>{
  e.waitUntil(caches.open(V).then(c=>c.addAll(ICONS)).then(()=>self.skipWaiting()));
});
self.addEventListener("activate",e=>{
  e.waitUntil(
    caches.keys()
      .then(k=>Promise.all(k.filter(x=>x!==V).map(x=>caches.delete(x))))
      .then(()=>self.clients.claim())
      .then(()=>self.clients.matchAll({type:"window"}))
      .then(cs=>cs.forEach(c=>c.postMessage({type:"reload"})))
  );
});
self.addEventListener("fetch",e=>{
  const u=new URL(e.request.url);
  if(e.request.method!=="GET"||u.origin!==location.origin)return;
  const icon=/\.(png|webmanifest)$/.test(u.pathname);
  if(icon){
    e.respondWith(caches.match(e.request).then(r=>r||fetch(e.request)));
    return;
  }
  // الصفحة والبيانات: الشبكة أوّلاً، ونخزّن نسخة للطوارئ
  e.respondWith(
    fetch(e.request).then(r=>{
      const c=r.clone(); caches.open(V).then(x=>x.put(e.request,c)); return r;
    }).catch(()=>caches.match(e.request).then(r=>r||caches.match("./index.html")))
  );
});
