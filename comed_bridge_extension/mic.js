/* Yan panel tarayıcının mikrofon izni kutusunu açamıyor. İzin bir kez bu
   eklenti sekmesinde alınır (aynı eklenti kökeni); sonra yan panel kaydı
   doğrudan başlatır. Burada ses kaydedilmez, mikrofon hemen bırakılır. */
"use strict";

const statusBox = document.getElementById("mic-status");
const retry = document.getElementById("mic-retry");

async function ask() {
  retry.classList.add("hidden");
  try {
    const stream = await navigator.mediaDevices.getUserMedia({audio: true});
    stream.getTracks().forEach((track) => track.stop());
    statusBox.className = "sp-note ok";
    statusBox.textContent = "İzin verildi. Bu sekme kapanıyor; yan panelden kaydı yeniden başlatın.";
    setTimeout(() => {
      chrome.tabs.getCurrent((tab) => { if (tab) chrome.tabs.remove(tab.id); });
    }, 1800);
  } catch (error) {
    statusBox.className = "sp-note bad";
    statusBox.textContent = error && error.name === "NotFoundError"
      ? "Mikrofon bulunamadı. Mikrofonu takıp tekrar deneyin."
      : "Mikrofon izni verilmedi. Adres çubuğundaki simgeden ya da Chrome Ayarlar → Gizlilik ve güvenlik → "
        + "Site ayarları → Mikrofon bölümünden OneNotes'a izin verip tekrar deneyin.";
    retry.classList.remove("hidden");
  }
}

retry.addEventListener("click", ask);
ask();
