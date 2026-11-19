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
