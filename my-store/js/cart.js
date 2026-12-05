// კალათა: მონაცემები, ჩვენება, გახსნა/დახურვა
var cart = {};
try{var s=localStorage.getItem("cart2");if(s)cart=JSON.parse(s)||{}}catch(e){cart={}}
function save(){try{localStorage.setItem("cart2",JSON.stringify(cart))}catch(e){}}
function find(id){return PRODUCTS.filter(function(p){return p.id==id})[0]}
function draw(){var ids=Object.keys(cart),n=0,t=0,w=$("items");w.innerHTML="";
  ids.forEach(function(id){var p=find(id),q=cart[id];n+=q;t+=q*p.p;
    var r=document.createElement("div");r.className="it";
    r.innerHTML='<div class="e"></div><div class="t"><div></div><div></div></div><div class="q"><button aria-label="ნაკლები">−</button><span></span><button aria-label="მეტი">+</button></div>';
    r.querySelector(".e").appendChild(img(p.imgs[0],p.n));
    var ts=r.querySelectorAll(".t div");ts[0].textContent=p.n;ts[1].textContent=p.p+" ₾";r.querySelector(".q span").textContent=q;
    var b=r.querySelectorAll(".q button");
    b[0].onclick=function(){cart[id]--;if(cart[id]<=0)delete cart[id];save();draw()};
    b[1].onclick=function(){cart[id]++;save();draw()};w.appendChild(r)});
  if(!ids.length)w.innerHTML='<div class="empty">კალათა ცარიელია. დაამატე პროდუქტი სიიდან.</div>';
  $("cnt").textContent=n;$("sum").textContent=t+" ₾";$("foot").style.display=ids.length?"":"none"}
function open_(){$("cart").classList.add("open");$("shade").classList.add("on")}
function close_(){$("cart").classList.remove("open");$("shade").classList.remove("on")}
