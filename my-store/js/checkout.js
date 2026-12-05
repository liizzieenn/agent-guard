// შეკვეთის გაფორმება, ტელეფონი, მისამართი და რუკა
$("buy").onclick=function(){var nm=$("nm").value.trim(),cc=$("cc").value,dg=$("ph").value.replace(/\D/g,""),ad=$("ad").value.trim();
  if(cc==="+995"&&dg.charAt(0)==="0")dg=dg.slice(1);
  var full=cc+dg;
  var bad=!nm?"შეავსე სახელი და გვარი.":(cc==="+995"?!/^5\d{8}$/.test(dg):(dg.length<6||dg.length>13))?"ტელეფონის ნომერი არასწორია."+(cc==="+995"?" საქართველოს მობილური: 9 ციფრი, იწყება 5-ით (მაგ. 555 12 34 56).":""):!ad?"შეიყვანე მისამართი.":"";
  if(bad){$("err").innerHTML='<div class="msg err">'+bad+'</div>';return}
  var t=$("sum").textContent;cart={};save();draw();
  $("items").innerHTML='<div class="ok"><div style="font-size:3rem">✅</div><b>შეკვეთა მიღებულია</b><p>გმადლობთ, '+nm.replace(/[<>&]/g,"")+'. ჯამი: '+t+'. დაგირეკავთ ნომერზე '+full+'.</p><p>მისამართი: '+ad.replace(/[<>&]/g,"")+(geo?' ('+geo+')':'')+'</p></div>';
  $("foot").style.display="none";$("err").innerHTML=""};
var geo="";
function upd(){$("mapl").href="https://www.google.com/maps/search/?api=1&query="+encodeURIComponent(geo||$("ad").value.trim())}
function lmsg(t){$("locmsg").textContent=t}
$("ad").oninput=function(){geo="";lmsg("");upd()};
$("mapl").onclick=function(e){if(!geo&&!$("ad").value.trim()){e.preventDefault();lmsg("ჯერ ჩაწერე მისამართი ან დააჭირე „ჩემი მდებარეობა“.")}};
// კოორდინატებიდან მისამართის ტექსტს ვიღებთ OpenStreetMap-ის Nominatim სერვისით (უფასოა, API გასაღები არ სჭირდება)
function addressFrom(la,lo){
  var url="https://nominatim.openstreetmap.org/reverse?format=jsonv2&addressdetails=1&zoom=18&accept-language=ka&lat="+la+"&lon="+lo;
  return fetch(url,{headers:{"Accept":"application/json"}}).then(function(r){if(!r.ok)throw new Error("http "+r.status);return r.json()}).then(function(d){
    var a=d.address||{};
    var street=[a.road||a.pedestrian||a.footway,a.house_number].filter(Boolean).join(" ");
    var area=a.suburb||a.neighbourhood||a.city_district;
    var city=a.city||a.town||a.village||a.municipality;
    var parts=[street,area,city].filter(function(x,i,arr){return x&&arr.indexOf(x)===i});
    return parts.length?parts.join(", "):(d.display_name||"");
  });
}
$("loc").onclick=function(){
  if(!navigator.geolocation){lmsg("მდებარეობა ამ ბრაუზერში მიუწვდომელია.");return}
  var btn=$("loc");btn.disabled=true;lmsg("ვეძებ მისამართს…");
  navigator.geolocation.getCurrentPosition(function(p){
    var la=p.coords.latitude.toFixed(5),lo=p.coords.longitude.toFixed(5);geo=la+","+lo;upd();
    var fail=function(){lmsg("მისამართი ვერ ამოვიცანი, მაგრამ მდებარეობა შენახულია. ჩაწერე მისამართი ხელით.")};
    addressFrom(la,lo).then(function(t){
      if(!t){fail();return}
      $("ad").value=t;
      lmsg("მისამართი ამოვიცანი. შეამოწმე რუკაზე და საჭიროებისას დააზუსტე, მაგალითად ბინის ნომერი.");
    }).catch(fail).then(function(){btn.disabled=false});
  },function(){btn.disabled=false;lmsg("მდებარეობაზე წვდომა ვერ მოხერხდა. ჩაწერე მისამართი ხელით.")},{timeout:10000,enableHighAccuracy:true});
};
