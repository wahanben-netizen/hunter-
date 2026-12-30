// HUNTER — 20261230-1241
// الصفحة والبيانات: الشبكة أوّلاً (باش التحديث يوصل فوراً)، والذاكرة للطوارئ.
// الأيقونات: الذاكرة أوّلاً.
const V="hunter-20261230-1241";
const ICONS=["./icon-192.png","./icon-512.png","./icon-180.png","./icon-32.png","./manifest.webmanifest",
"./ui/candle.svg","./ui/clock.svg","./ui/arch.svg","./ui/run.svg","./ui/wait.svg",
"./ui/stop.svg","./ui/tgt.svg","./ui/floor.svg","./ui/day.svg","./ui/expo.svg"];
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
  if(/\.(png|webmanifest)$/.test(u.pathname)){
    e.respondWith(caches.match(e.request).then(r=>r||fetch(e.request)));
    return;
  }
  e.respondWith(
    fetch(e.request).then(r=>{
      const c=r.clone(); caches.open(V).then(x=>x.put(e.request,c)); return r;
    }).catch(()=>caches.match(e.request).then(r=>r||caches.match("./index.html")))
  );
});
