
const TZ = "Asia/Vladivostok";
const FINAL_LETTER_ID = 18;
const FINAL_STORAGE_KEY = "do-nashey-vstrechi-final-opened";

const grid = document.getElementById("letters");
const dialog = document.getElementById("letter-dialog");
const welcome = document.getElementById("welcome");
const home = document.getElementById("home-content");
const finalScreen = document.getElementById("final-screen");

let letters = [];
let finalPending = false;

document.getElementById("begin-button").addEventListener("click", () => {
  welcome.hidden = true;
  home.hidden = false;

  window.scrollTo({
    top: 0,
    behavior: "smooth"
  });
});

function clock() {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: TZ,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23"
  }).formatToParts(new Date());

  return Object.fromEntries(
    parts.map(part => [part.type, part.value])
  );
}

function unlocked(letter) {
  return Boolean(letter.title && letter.content);
}

function pretty(date) {
  return new Intl.DateTimeFormat("ru-RU", {
    day: "numeric",
    month: "long",
    timeZone: TZ
  }).format(new Date(date + "T12:00:00+10:00"));
}

function finalWasOpened() {
  try {
    return localStorage.getItem(FINAL_STORAGE_KEY) === "true";
  } catch {
    return false;
  }
}

function revealFinal() {
  if (!finalScreen) return;

  const lastLetter = letters.find(
    letter => letter.id === FINAL_LETTER_ID
  );

  if (!lastLetter || !unlocked(lastLetter)) return;

  finalScreen.hidden = false;

  requestAnimationFrame(() => {
    finalScreen.scrollIntoView({
      behavior: "smooth",
      block: "center"
    });
  });
}

function show(letter) {
  document.getElementById("dialog-date").textContent =
    pretty(letter.open_date);

  document.getElementById("dialog-title").textContent =
    letter.title;

  const box = document.getElementById("dialog-content");

  box.replaceChildren();

  letter.content.split(/\n\s*\n/).forEach(paragraph => {
    const p = document.createElement("p");
    p.textContent = paragraph;
    box.append(p);
  });

  if (letter.id === FINAL_LETTER_ID) {
    finalPending = true;

    try {
      localStorage.setItem(FINAL_STORAGE_KEY, "true");
    } catch {
      // Финал всё равно откроется после закрытия письма.
    }
  }

  dialog.showModal();
}

function closeLetter() {
  dialog.close();
}

document
  .querySelector(".close-dialog")
  .addEventListener("click", closeLetter);

dialog.addEventListener("click", event => {
  if (event.target === dialog) {
    closeLetter();
  }
});

dialog.addEventListener("close", () => {
  if (finalPending) {
    finalPending = false;
    revealFinal();
  }
});

function render() {
  grid.replaceChildren();

  let count = 0;

  letters.forEach((letter, index) => {
    const isOpen = unlocked(letter);

    if (isOpen) count++;

    const card = document.createElement("article");

    card.className =
      "letter-card " + (isOpen ? "available" : "locked");

    card.style.animationDelay =
      Math.min(index * 35, 500) + "ms";

    const icon = document.createElement("div");
    icon.className = "envelope";
    icon.textContent = isOpen ? "✉" : "♡";

    const date = document.createElement("span");
    date.className = "letter-date";
    date.textContent = pretty(letter.open_date);

    const title = document.createElement("h3");
    title.textContent = isOpen
      ? letter.title
      : "Письмо хранит секрет";

    const button = document.createElement("button");

    button.textContent = isOpen
      ? "Открыть письмо →"
      : "Откроется в 12:00";

    button.disabled = !isOpen;

    if (isOpen) {
      button.addEventListener("click", () => show(letter));
    }

    card.append(icon, date, title, button);
    grid.append(card);
  });

  document.getElementById("progress-count").textContent =
    count + " из " + letters.length;

  document.getElementById("progress-bar").style.width =
    (letters.length ? count / letters.length * 100 : 0) + "%";

  if (finalWasOpened()) {
    revealFinal();
  }
}

fetch(
  "https://do-nashey-vstrechi-api.onrender.com/api/letters",
  { cache: "no-store" }
)
  .then(response => {
    if (!response.ok) throw new Error("Ошибка загрузки");
    return response.json();
  })
  .then(data => {
    letters = data.sort((a, b) => a.id - b.id);

    render();

    setInterval(render, 30000);
  })
  .catch(() => {
    grid.textContent = "Письма скоро появятся здесь ❤️";
  });

function countdown() {
  const time = clock();

  const now = Date.UTC(
    Number(time.year),
    Number(time.month) - 1,
    Number(time.day),
    Number(time.hour) - 10,
    Number(time.minute),
    Number(time.second)
  );

  const target = Date.UTC(2027, 0, 14, 0, -10);
  const difference = target - now;

  const output = document.getElementById("countdown-value");

  if (difference <= 0) {
    output.textContent = "Сегодня наша встреча ❤️";
    return;
  }

  const days = Math.floor(difference / 86400000);
  const hours = Math.floor(difference % 86400000 / 3600000);
  const minutes = Math.floor(difference % 3600000 / 60000);

  output.textContent =
    days + " дн. " +
    hours + " ч. " +
    minutes + " мин.";
}

countdown();
setInterval(countdown, 30000);
