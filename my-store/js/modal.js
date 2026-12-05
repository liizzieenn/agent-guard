// პროდუქტის დეტალური ფანჯარა
function show(p){var m=$("modal");
  function view(i){$("mv").innerHTML="";$("mv").appendChild(img(p.imgs[i],p.n));
    [].forEach.call(document.querySelectorAll(".th"),function(b,j){b.setAttribute("aria-pressed",j===i)})}
  $("mt").textContent=p.n;$("mc").textContent=p.c;$("md").textContent=p.d;$("mp").textContent=p.p+" ₾";
  var th=$("ths");th.innerHTML="";
  if(p.imgs.length>1)p.imgs.forEach(function(s,i){var b=document.createElement("button");b.className="th";b.appendChild(img(s,""));b.setAttribute("aria-label","ფოტო "+(i+1));b.onclick=function(){view(i)};th.appendChild(b)});
  $("madd").onclick=function(){cart[p.id]=(cart[p.id]||0)+1;save();draw();m.hidden=true;open_()};
  view(0);m.hidden=false;$("mx").focus()}
$("mx").onclick=function(){$("modal").hidden=true};
$("modal").onclick=function(e){if(e.target===this)this.hidden=true};
document.addEventListener("keydown",function(e){if(e.key==="Escape"){$("modal").hidden=true;close_()}});
