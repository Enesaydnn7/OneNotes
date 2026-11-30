// Giriş ekranları: şifreyi göster/gizle.
document.querySelectorAll(".eye").forEach(function (btn) {
  btn.addEventListener("click", function () {
    var input = document.getElementById(btn.getAttribute("aria-controls"));
    var show = input.type === "password";
    input.type = show ? "text" : "password";
    btn.setAttribute("aria-pressed", String(show));
    btn.setAttribute("aria-label", show ? "Şifreyi gizle" : "Şifreyi göster");
    input.focus();
  });
});

// Mobil kurum girişi bitti: uygulamaya kendiliğinden dön (sayfada satır içi betik yok, CSP).
document.addEventListener("DOMContentLoaded", () => {
  const link = document.querySelector("[data-otomatik-don]");
  if (link) setTimeout(() => { location.href = link.getAttribute("href"); }, 300);
});
