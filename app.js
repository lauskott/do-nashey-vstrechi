const TZ="Asia/Vladivostok";
const grid=document.getElementById("letters"),dialog=document.getElementById("letter-dialog");
function today(){return new Intl.DateTimeFormat("en-CA",{timeZone:TZ,year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date())}
function prettyDate(s){return new Intl.DateTimeFormat("ru-RU",{day:"numeric",month:"long",timeZone:TZ}).format(new Date(s+"T12:00:00+10:00"))}
function showLetter(l){document.getElementById("dialog-date").textContent=prettyDate(l.open_date);document.getElementById("dialog-title").textContent=l.title;const box=document.getElementById("dialog-content");box.replaceChildren();l.content.split("\n\n").forEach(x=>{const p=document.createElement("p");p.textContent=x;box.append(p)});dialog.showModal()}
document.querySelector(".close-dialog").addEventListener("click",()=>dialog.close());
dialog.addEventListener("click",e=>{if(e.target===dialog)dialog.close()});
function render(data){grid.replaceChildren();data.forEach(l=>{const open=l.open_date<=today()&&l.published;const card=document.createElement("article");card.className="letter-card "+(open?"available":"locked");const icon=document.createElement("div");icon.className="envelope";icon.textContent=open?"✉":"♡";const date=document.createElement("span");date.className="letter-date";date.textContent=prettyDate(l.open_date);const title=document.createElement("h3");title.textContent=open?l.title:"Письмо ждёт своего дня";const button=document.createElement("button");button.textContent=open?"Открыть письмо →":"Откроется в свой день";button.disabled=!open;if(open)button.addEventListener("click",()=>showLetter(l));card.append(icon,date,title,button);grid.append(card)})}
fetch("letters.json").then(r=>{if(!r.ok)throw Error();return r.json()}).then(render).catch(()=>{grid.textContent="Письма скоро появятся здесь ❤️"});
function countdown(){const target=new Date("2027-01-14T12:00:00+10:00"),ms=target-new Date(),out=document.getElementById("countdown-value");if(ms<=0){out.textContent="Пора обниматься! ❤️";return}out.textContent=Math.floor(ms/86400000)+" дн. "+Math.floor(ms%86400000/3600000)+" ч. "+Math.floor(ms%3600000/60000)+" мин."}
countdown();setInterval(countdown,30000);
