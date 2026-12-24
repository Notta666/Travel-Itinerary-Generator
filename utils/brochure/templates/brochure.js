/* 行旅手记 · 手册脚本（Leaflet 已在此前内联）。外部文本一律用 textContent 写入，不拼 HTML。 */
var MAP_ITEMS={{ map_json|safe }};
var MAP_LEGS={{ legs_json|safe }};
var BASEMAPS={{ basemaps_json|safe }};
var MAP_COLORS={{ colors_json|safe }};
/* 文件里始终留空；只有从网页端 /result 打开时由服务器临时填入（renderer.with_amap_js_key） */
var AMAP_JS_KEY="";
var eng=null,pins=[],currentDay='all',selectedHotels={},mapWide=false;

/* ===== 主题（持久化键 tg-theme；初始 class 已在 <head> 脚本里设好） ===== */
function applyTheme(dark,skipMap){
  var h=document.documentElement;
  if(dark)h.classList.add('dark');else h.classList.remove('dark');
  var labels=document.querySelectorAll('[data-m]');
  for(var i=0;i<labels.length;i++){
    labels[i].classList.toggle('on',(labels[i].getAttribute('data-m')==='dark')===dark);
  }
  if(eng&&!skipMap)eng.dark(dark);
}
function toggleT(){
  var dark=!document.documentElement.classList.contains('dark');
  applyTheme(dark);
  try{localStorage.setItem('tg-theme',dark?'dark':'light');}catch(e){}
}

/* ===== 地图：网页端打开且配了 Key 用高德 JS 地图；手册文件用内置 Leaflet + 高德瓦片，瓦片也连不上时露出内嵌底图 =====
   两种引擎只负责底图、画线、放图钉；坐标一律 [经度, 纬度]（GCJ-02）。 */
var AMAP_WAIT_MS=10000;
function isDark(){return document.documentElement.classList.contains('dark');}
function flip(p){return [p[1],p[0]];}

function leafletEngine(el){
  var m=L.map(el,{zoomControl:false,attributionControl:false,scrollWheelZoom:false}).setView([35,105],4);
  /* 内嵌底图垫在瓦片下面：预览器拦掉外部请求时仍有完整地图 */
  m.createPane('baked').style.zIndex=150;
  var baked=L.layerGroup().addTo(m),hd=L.Browser.retina,g=L.layerGroup().addTo(m);
  var tiles=L.tileLayer(hd?'https://wprd0{s}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scl=1&style=7&x={x}&y={y}&z={z}'
    :'https://webrd0{s}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z={z}',
    {subdomains:'1234',maxZoom:18,detectRetina:hd,className:'ink-tiles'});
  var note=document.getElementById('mapOffline'),online=false;
  tiles.on('tileload',function(){online=true;note.hidden=true;});
  tiles.on('tileerror',function(){if(!online&&BASEMAPS.length)note.hidden=false;});
  tiles.addTo(m);
  L.control.attribution({prefix:false,position:'bottomleft'}).addAttribution('© 高德地图').addTo(m);
  L.control.scale({imperial:false,position:'bottomright'}).addTo(m);
  return {
    name:'leaflet',
    base:function(day){
      baked.clearLayers();
      BASEMAPS.forEach(function(b){
        if(b.day==='all'||b.day===day)L.imageOverlay(b.u,[[b.b[1],b.b[0]],[b.b[3],b.b[2]]],{pane:'baked',className:'ink-tiles',interactive:false}).addTo(baked);
      });
    },
    clear:function(){g.clearLayers();},
    line:function(path,color,w,dash){
      var ll=path.map(flip);
      L.polyline(ll,{color:'#fff',weight:w+3,opacity:.95,interactive:false}).addTo(g);
      L.polyline(ll,{color:color,weight:w,opacity:1,dashArray:dash?dash.join(' '):null,lineCap:dash?'butt':'round',interactive:false}).addTo(g);
    },
    pin:function(node,p,z,click){
      L.marker(flip(p),{icon:L.divIcon({html:node,className:'mkw',iconSize:[28,28],iconAnchor:[14,14]}),zIndexOffset:z}).on('click',click).addTo(g);
    },
    fit:function(pts){m.invalidateSize();m.fitBounds(L.latLngBounds(pts.map(flip)),{paddingTopLeft:[44,44],paddingBottomRight:[44,64],maxZoom:16,animate:false});},
    px:function(p){return m.latLngToContainerPoint(flip(p));},
    zoom:function(d){m.setZoom(m.getZoom()+d);},
    onView:function(cb){m.on('moveend',cb);},
    resize:function(){m.invalidateSize();},
    dark:function(){}
  };
}
function amapEngine(el,ready){
  var style=function(d){return 'amap://styles/'+(d?'dark':'normal');};
  var m=new AMap.Map(el,{viewMode:'2D',zoom:10,center:firstPoint(),scrollWheel:false,showIndoorMap:false,
    mapStyle:style(isDark()),WebGLParams:{preserveDrawingBuffer:true}});
  var over=[];
  function add(o){over.push(o);m.add(o);}
  m.on('complete',ready);
  AMap.plugin(['AMap.Scale'],function(){m.addControl(new AMap.Scale({position:'RB'}));});
  return {
    name:'amap',
    base:function(){},
    clear:function(){m.remove(over);over=[];},
    line:function(path,color,w,dash){
      add(new AMap.Polyline({path:path,strokeColor:color,strokeWeight:w,strokeOpacity:1,isOutline:true,outlineColor:'#fff',borderWeight:1.5,
        lineJoin:'round',lineCap:dash?'butt':'round',showDir:!dash&&w>=6,strokeStyle:dash?'dashed':'solid',strokeDasharray:dash||[0,0],zIndex:50,bubble:true}));
    },
    pin:function(node,p,z,click){
      var k=new AMap.Marker({position:p,content:node,anchor:'center',zIndex:100+z});
      k.on('click',click);add(k);
    },
    fit:function(pts){
      var x=pts.map(function(p){return p[0];}),y=pts.map(function(p){return p[1];});
      m.setBounds(new AMap.Bounds([Math.min.apply(0,x),Math.min.apply(0,y)],[Math.max.apply(0,x),Math.max.apply(0,y)]),true,[44,64,44,44]);
      if(m.getZoom()>16)m.setZoom(16,true);
    },
    px:function(p){var q=m.lngLatToContainer(p);return {x:q.x,y:q.y};},
    zoom:function(d){m.setZoom(m.getZoom()+d);},
    onView:function(cb){m.on('moveend',cb);m.on('zoomend',cb);},
    resize:function(){m.resize();},
    dark:function(d){m.setMapStyle(style(d));},
    destroy:function(){m.destroy();}
  };
}

function firstPoint(){for(var i=0;i<MAP_ITEMS.length;i++)if(MAP_ITEMS[i].loc)return MAP_ITEMS[i].loc;return [105,35];}
function itemsFor(day){
  return MAP_ITEMS.filter(function(it){
    if(!it.loc||it.loc.length<2)return false;
    if(day!=='all'&&it.day!==day)return false;
    return it.type!=='hotel'||it.hIdx===selectedHotels[it.day];
  });
}
function dayColor(d){return MAP_COLORS[d]||'#1C1C1C';}
function shortName(n){return n.replace(/[（(][^（）()]*[）)]\s*$/,'')||n;}
function meters(a,b){
  var k=Math.cos((a[1]+b[1])/2*Math.PI/180),dx=(a[0]-b[0])*k,dy=a[1]-b[1];
  return Math.sqrt(dx*dx+dy*dy)*111200;
}
/* 机场 / 车站离其余地点很远时，默认只框住主要活动区，否则市区的点会挤成一团 */
function mainArea(pts){
  if(pts.length<4)return pts;
  var mid=function(k){var a=pts.map(function(p){return p[k];}).sort(function(x,y){return x-y;});return a[a.length>>1];};
  var c=[mid(0),mid(1)],near=pts.filter(function(p){return meters(p,c)<9000;});
  return near.length>=3?near:pts;
}
function makePin(it,small){
  var hotel=it.type==='hotel',box=document.createElement('div'),dot=document.createElement('div');
  box.className='mk'+(hotel?' h':'')+(small?' s':'');
  dot.className='md';dot.textContent=hotel?'宿':String(it.seq);
  if(!hotel)dot.style.background=dayColor(it.day);
  box.appendChild(dot);
  if(!small){var t=document.createElement('div');t.className='ml';t.textContent=shortName(it.name);box.appendChild(t);}
  return box;
}
/* 店名标签避让：依次试右、左、上、下，都会压住别的就先不显示（点图钉仍可看），放大后会再出现 */
function layoutLabels(){
  var el=document.getElementById('map');
  if(!eng||!el)return;
  var W=el.clientWidth,H=el.clientHeight,used=pins.map(function(p){var q=eng.px(p.it.loc);p.q=q;return [q.x-15,q.y-15,q.x+15,q.y+15,p];});
  used.push([0,0,54,90],[0,H-30,110,H],[W-120,H-30,W,H]);
  var wide=document.getElementById('mapWide');
  if(!wide.hidden)used.push([W-wide.offsetWidth-18,0,W,wide.offsetHeight+16]);
  pins.forEach(function(p){
    var t=p.node.querySelector('.ml');
    if(!t)return;
    var w=t.offsetWidth,h=t.offsetHeight,x=p.q.x,y=p.q.y;
    var tries=[['r',x+18,y-h/2],['l',x-18-w,y-h/2],['t',x-w/2,y-18-h],['b',x-w/2,y+18]],side='';
    for(var i=0;i<4&&!side;i++){
      var r=[tries[i][1],tries[i][2],tries[i][1]+w,tries[i][2]+h];
      var bad=r[0]<0||r[1]<0||r[2]>W||r[3]>H||used.some(function(o){return o[4]!==p&&r[0]<o[2]&&r[2]>o[0]&&r[1]<o[3]&&r[3]>o[1];});
      if(!bad){side=tries[i][0];used.push(r);}
    }
    t.className='ml'+(side?' '+side:'');
  });
}
function showCard(it){
  var c=document.getElementById('mapCard');
  c.textContent='';
  var n=document.createElement('div'),a=document.createElement('a'),x=document.createElement('button');
  n.className='n';n.textContent=(it.type==='hotel'?'住处 · ':it.seq+' · ')+it.name;
  if(it.time){var s=document.createElement('small');s.textContent=it.time;n.appendChild(s);}
  a.className='go';a.textContent='在高德打开';a.target='_blank';a.rel='noopener noreferrer';
  a.href='https://uri.amap.com/marker?position='+it.loc[0]+','+it.loc[1]+'&name='+encodeURIComponent(it.name)+'&src=travel-brochure&callnative=1';
  x.type='button';x.className='x';x.textContent='×';x.setAttribute('aria-label','关闭');x.onclick=function(){c.hidden=true;};
  c.appendChild(n);c.appendChild(a);c.appendChild(x);c.hidden=false;
}
var DASH={walk:[7,8],ferry:[14,11],line:[4,10]};
function renderMap(day){
  if(!eng)return;
  var all=day==='all',items=itemsFor(day),pts=items.map(function(it){return it.loc;});
  eng.clear();eng.base(day);pins=[];
  document.getElementById('mapCard').hidden=true;
  MAP_LEGS.forEach(function(l){
    if(!all&&l.day!==day)return;
    l.segs.forEach(function(s){eng.line(s.p,dayColor(l.day),all?4:6,DASH[s.m]);});
  });
  items.forEach(function(it){
    var node=makePin(it,all);
    eng.pin(node,it.loc,it.type==='hotel'?0:50,function(){showCard(it);});
    pins.push({it:it,node:node});
  });
  var near=all?pts:mainArea(pts),btn=document.getElementById('mapWide');
  btn.hidden=near.length===pts.length;
  btn.textContent=mapWide?'放大主要活动区':'看当天全部地点';
  if(pts.length){
    var show=mapWide?pts:near,seen={};
    items.forEach(function(it){if(it.type!=='hotel'&&show.indexOf(it.loc)>=0)seen[it.day+'-'+it.seq]=1;});
    MAP_LEGS.forEach(function(l){ // 两头都在画面里的路段，整段线也要框进来
      if(seen[l.day+'-'+l.a]&&seen[l.day+'-'+l.b])l.segs.forEach(function(s){show=show.concat(s.p);});
    });
    eng.fit(show);
  }
  layoutLabels();
}
function showLegs(day){
  var rows=document.querySelectorAll('.leg');
  for(var i=0;i<rows.length;i++){
    rows[i].classList.toggle('off',day!=='all'&&rows[i].getAttribute('data-day')!==String(day));
    rows[i].classList.remove('on');
  }
}
function switchMapDay(day){
  currentDay=day;mapWide=false;
  var tabs=document.querySelectorAll('.mt');
  for(var i=0;i<tabs.length;i++){
    tabs[i].classList.toggle('on',tabs[i].getAttribute('data-day')===String(day));
  }
  showLegs(day);
  renderMap(day);
}
function toggleWide(){mapWide=!mapWide;renderMap(currentDay);}
function mapZoom(d){if(eng)eng.zoom(d);}
function focusLeg(i){
  var l=MAP_LEGS[i],rows=document.querySelectorAll('.leg');
  if(!l||!eng)return;
  for(var k=0;k<rows.length;k++)rows[k].classList.toggle('on',k===i);
  eng.fit(l.segs.reduce(function(a,s){return a.concat(s.p);},[]));
  layoutLabels();
  document.getElementById('mapBox').scrollIntoView({block:'nearest',behavior:'smooth'});
}
function selectHotel(day,idx){
  selectedHotels[day]=idx;
  var cards=document.querySelectorAll('.ht[data-day="'+day+'"]');
  for(var i=0;i<cards.length;i++){
    var on=parseInt(cards[i].getAttribute('data-idx'),10)===idx;
    cards[i].classList.toggle('sel',on);
    cards[i].setAttribute('aria-pressed',on?'true':'false');
  }
  if(currentDay==='all'||currentDay===day)renderMap(currentDay);
}
function useEngine(e){
  eng=e;
  eng.onView(layoutLabels);
  renderMap(currentDay);
}
function useLeaflet(){
  var el=document.getElementById('map');
  if(typeof L==='undefined'){
    document.getElementById('mapBox').style.display='none';
    document.getElementById('mapFallback').style.display='block';
    return;
  }
  useEngine(leafletEngine(el));
}
/* 底图画出来了没有：缩成小图数颜色。Key 失效时高德只给一张灰底，也不报错，只能这样看 */
function painted(el){
  var cv=el.querySelector('canvas'),t=document.createElement('canvas'),seen={},n=0;
  if(!cv||!cv.width)return false;
  t.width=t.height=48;
  var g=t.getContext('2d',{willReadFrequently:true});
  g.drawImage(cv,0,0,48,48);
  var d=g.getImageData(0,0,48,48).data;
  for(var i=0;i<d.length;i+=4){
    var k=(d[i]>>4)+','+(d[i+1]>>4)+','+(d[i+2]>>4);
    if(d[i+3]&&!seen[k]){seen[k]=1;n++;}
  }
  return n>=5;
}
/* 高德脚本加载不了、Key 无效或超时，都退回 Leaflet */
function useAmap(){
  var el=document.getElementById('map'),done=false,ready=false,e=null;
  function fail(why){
    if(done)return;
    done=true;
    if(window.console)console.warn('高德地图未能加载，改用内置地图：'+why);
    try{if(e)e.destroy();}catch(err){}
    el.textContent='';el.removeAttribute('style');el.className='map';
    useLeaflet();
  }
  var s=document.createElement('script');
  s.src='https://webapi.amap.com/maps?v=2.0&key='+encodeURIComponent(AMAP_JS_KEY);
  s.onerror=function(){fail('脚本加载失败');};
  s.onload=function(){
    if(done)return;
    try{e=amapEngine(el,function(){ready=true;});}catch(err){fail(err);}
  };
  /* 页面在后台标签里时浏览器会暂停绘制，complete 不会触发：只在页面可见时计时 */
  var waited=0,timer=setInterval(function(){
    if(done){clearInterval(timer);return;}
    if(document.hidden)return;
    waited+=250;
    try{if(ready&&painted(el)){done=true;useEngine(e);return;}}catch(err){fail(err);return;}
    if(waited>=AMAP_WAIT_MS)fail('超时或 Key 无效');
  },250);
  document.head.appendChild(s);
}
function initMap(){
  if(!document.getElementById('map'))return;
  var first=document.querySelector('.mt.on');
  if(first){var v=first.getAttribute('data-day');currentDay=(v==='all')?'all':parseInt(v,10);}
  var sel=document.querySelectorAll('.ht.sel[data-day]');
  for(var i=0;i<sel.length;i++){
    selectedHotels[parseInt(sel[i].getAttribute('data-day'),10)]=parseInt(sel[i].getAttribute('data-idx'),10);
  }
  showLegs(currentDay);
  if(AMAP_JS_KEY&&navigator.onLine!==false)useAmap();else useLeaflet();
  var box=document.getElementById('mapBox'),el=document.getElementById('map'),printing=false;
  function resize(){if(eng&&!printing){eng.resize();layoutLabels();}}
  /* 打印时地图来不及按纸宽重画：先锁住屏幕上的尺寸，打完再放开 */
  function lock(on){
    printing=on;
    box.style.width=on?box.offsetWidth+'px':'';
    el.style.height=on?el.offsetHeight+'px':'';
    el.style.maxHeight=on?'none':'';
    /* 画面外的图钉会把打印版面撑宽，整页文字跟着缩小 */
    if(eng)pins.forEach(function(p){
      var q=eng.px(p.it.loc),w=p.node.closest('.amap-marker');
      if(w)w.style.display=on&&(q.x<0||q.y<0||q.x>el.clientWidth||q.y>el.clientHeight)?'none':'';
    });
  }
  window.addEventListener('load',resize);
  window.addEventListener('resize',resize);
  window.addEventListener('beforeprint',function(){lock(true);});
  window.addEventListener('afterprint',function(){lock(false);resize();});
}

/* ===== 启动 ===== */
document.addEventListener('click',function(e){
  var d=document.querySelector('.exp[open]');
  if(d&&!d.contains(e.target))d.removeAttribute('open');
});
document.addEventListener('keydown',function(e){
  var t=e.target;
  if((e.key==='Enter'||e.key===' ')&&t&&t.classList&&(t.classList.contains('leg')||(t.classList.contains('ht')&&t.hasAttribute('data-idx')))){
    e.preventDefault();t.click();
  }
});
applyTheme(document.documentElement.classList.contains('dark'),true);
try{initMap();}catch(err){
  var mp=document.getElementById('mapBox'),fb=document.getElementById('mapFallback');
  if(mp)mp.style.display='none';
  if(fb)fb.style.display='block';
}
