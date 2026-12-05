// პროდუქტების სია და კატეგორიები
var cat="ყველა",term="";
function cats(){var l=["ყველა"];PRODUCTS.forEach(function(p){if(l.indexOf(p.c)<0)l.push(p.c)});
  $("cats").innerHTML="";l.forEach(function(c){var b=document.createElement("button");b.textContent=c;b.setAttribute("aria-pressed",c===cat);
  b.onclick=function(){cat=c;cats();grid()};$("cats").appendChild(b)})}
function grid(){var g=$("grid");g.innerHTML="";
  var l=PRODUCTS.filter(function(p){return(cat==="ყველა"||p.c===cat)&&p.n.toLowerCase().indexOf(term)>=0});
  if(!l.length){g.innerHTML='<div class="empty">ვერაფერი მოიძებნა. სცადე სხვა სიტყვა ან კატეგორია.</div>';return}
  l.forEach(function(p){var d=document.createElement("article");d.className="p";
    d.innerHTML='<div class="pic"></div><div class="b"><h3><button class="lnk"></button></h3><small></small><div class="row"><span class="price"></span><button class="add">დამატება</button></div></div>';
    d.querySelector(".pic").appendChild(img(p.imgs[0],p.n));
    d.querySelector(".lnk").textContent=p.n;d.querySelector("small").textContent=p.c;d.querySelector(".price").textContent=p.p+" ₾";
    d.querySelector(".add").onclick=function(){cart[p.id]=(cart[p.id]||0)+1;save();draw();open_()};
    d.querySelector(".pic").onclick=d.querySelector(".lnk").onclick=function(){show(p)};g.appendChild(d)})}
