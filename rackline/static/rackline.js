document.addEventListener("click", (event) => {
  const toggle = event.target.closest("[data-overlay]");
  if (!toggle) return;
  const image = document.getElementById(toggle.getAttribute("aria-controls"));
  if (!image) return;
  const active = toggle.getAttribute("aria-pressed") === "true";
  toggle.setAttribute("aria-pressed", String(!active));
  image.src = active ? image.dataset.scan : image.dataset.debug;
});

document.addEventListener("htmx:beforeSwap", (event) => {
  const { target, xhr } = event.detail;
  if (target?.id === "review-panels" && [400, 409].includes(xhr.status)) {
    event.detail.shouldSwap = true;
    event.detail.isError = false;
  }
});

document.addEventListener("htmx:afterSwap", (event) => {
  if (event.detail.target?.id === "conversation") {
    document.getElementById("ask-empty")?.remove();
    const question = document.getElementById("question");
    if (question) question.value = "";
  }
});
