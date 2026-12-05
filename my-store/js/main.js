// გვერდის ღილაკები და გაშვება
$("open").onclick=open_;$("close").onclick=close_;$("shade").onclick=close_;
$("q").oninput=function(e){term=e.target.value.trim().toLowerCase();grid()};
cats();grid();draw();
