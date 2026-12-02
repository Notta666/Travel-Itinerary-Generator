/* 行旅手记 · 手册脚本（Leaflet 已在此前内联）。地图标记只用固定字符；弹层一律 textContent。 */
var MAP_ITEMS={{ map_json|safe }};
var map=null,layer=null,currentDay='all',selectedHotels={};

/* ===== 数字 → 中文序号（与视图层 cn_num 一致） ===== */
var CN_DIGITS='零一二三四五六七八九';
function cn(n){
  n=parseInt(n,10);
  if(!(n>0&&n<100))return String(n);
  if(n<10)return CN_DIGITS.charAt(n);
  var t=Math.floor(n/10),o=n%10;
  return (t===1?'':CN_DIGITS.charAt(t))+'十'+(o?CN_DIGITS.charAt(o):'');
}

/* ===== 主题（持久化键 tg-theme；初始 class 已在 <head> 脚本里设好） ===== */
function applyTheme(dark,skipMap){
  var h=document.documentElement;
  if(dark)h.classList.add('dark');else h.classList.remove('dark');
  var labels=document.querySelectorAll('[data-m]');
  for(var i=0;i<labels.length;i++){
    labels[i].classList.toggle('on',(labels[i].getAttribute('data-m')==='dark')===dark);
  }
  if(map&&!skipMap)renderMap(currentDay,true);
}
function toggleT(){
  var dark=!document.documentElement.classList.contains('dark');
  applyTheme(dark);
  try{localStorage.setItem('tg-theme',dark?'dark':'light');}catch(e){}
}

/* ===== 图片加载失败 → 文字卡（不拼接 HTML 字符串） ===== */
function inkNoPhoto(img){
  img.onerror=null;
  var card=document.createElement('div');
  card.className='nophoto';
  var s=document.createElement('span');
  s.textContent=img.getAttribute('data-w')||'';
  card.appendChild(s);
  var stop=img.closest?img.closest('.stop'):null;
  if(stop)stop.classList.add('np');
  if(img.parentNode)img.parentNode.replaceChild(card,img);
}

/* ===== 地图（Leaflet + 高德瓦片） ===== */
function itemsFor(day){
  var out=[];
  MAP_ITEMS.forEach(function(it){
    if(!it.loc||it.loc.length<2)return;
    if(day!=='all'&&it.day!==day)return;
    if(it.type==='hotel'&&it.hIdx!==selectedHotels[it.day])return;
    out.push(it);
  });
  return out;
}
function markerIcon(it){
  var hotel=it.type==='hotel';
  return L.divIcon({
    html:'<div class="mk'+(hotel?' h':'')+'">'+(hotel?'宿':cn(it.seq))+'</div>',
    className:'mkw',iconSize:[24,24],iconAnchor:[12,12]
  });
}
function renderMap(day,keepView){
  if(!map)return;
  layer.clearLayers();
  var items=itemsFor(day),coords=[],routes={};
  items.forEach(function(it){
    var ll=[it.loc[1],it.loc[0]];
    var m=L.marker(ll,{icon:markerIcon(it)}).addTo(layer);
    var box=document.createElement('div');
    box.textContent=(it.type==='hotel'?'住处 · ':'')+it.name;
    m.bindPopup(box,{closeButton:false});
    coords.push(ll);
    if(it.type!=='hotel'){(routes[it.day]=routes[it.day]||[]).push(ll);}
  });
  Object.keys(routes).forEach(function(k){
    if(routes[k].length>=2){
      L.polyline(routes[k],{color:'#1C1C1C',weight:1.5,dashArray:'4 6',className:'ink-route',interactive:false}).addTo(layer);
    }
  });
  if(keepView)return;
  if(coords.length>=2)map.fitBounds(L.latLngBounds(coords),{padding:[36,36],maxZoom:16});
  else if(coords.length===1)map.setView(coords[0],15);
}
function switchMapDay(day){
  currentDay=day;
  var tabs=document.querySelectorAll('.mt');
  for(var i=0;i<tabs.length;i++){
    tabs[i].classList.toggle('on',tabs[i].getAttribute('data-day')===String(day));
  }
  renderMap(day);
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
function initMap(){
  var el=document.getElementById('map');
  if(!el)return;
  if(typeof L==='undefined'){
    el.style.display='none';
    var f=document.getElementById('mapFallback');
    if(f)f.style.display='block';
    return;
  }
  var first=document.querySelector('.mt');
  if(first){var v=first.getAttribute('data-day');currentDay=(v==='all')?'all':parseInt(v,10);}
  var sel=document.querySelectorAll('.ht.sel[data-day]');
  for(var i=0;i<sel.length;i++){
    selectedHotels[parseInt(sel[i].getAttribute('data-day'),10)]=parseInt(sel[i].getAttribute('data-idx'),10);
  }
  map=L.map(el,{zoomControl:true,attributionControl:false});
  map.setView([35,105],4);
  L.tileLayer('https://webrd0{s}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z={z}',
    {subdomains:'1234',maxZoom:18,className:'ink-tiles'}).addTo(map);
  layer=L.layerGroup().addTo(map);
  renderMap(currentDay);
  window.addEventListener('load',function(){map.invalidateSize();});
  window.addEventListener('beforeprint',function(){map.invalidateSize();});
}

/* ===== 启动 ===== */
document.addEventListener('click',function(e){
  var d=document.querySelector('.exp[open]');
  if(d&&!d.contains(e.target))d.removeAttribute('open');
});
document.addEventListener('keydown',function(e){
  var t=e.target;
  if((e.key==='Enter'||e.key===' ')&&t&&t.classList&&t.classList.contains('ht')&&t.hasAttribute('data-idx')){
    e.preventDefault();t.click();
  }
});
applyTheme(document.documentElement.classList.contains('dark'),true);
try{initMap();}catch(err){
  var mp=document.getElementById('map'),fb=document.getElementById('mapFallback');
  if(mp)mp.style.display='none';
  if(fb)fb.style.display='block';
}
