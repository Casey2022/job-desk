// Small helpers. Every page also works without them, except the copy button.
document.addEventListener("submit", (event) => {
  const form = event.target;
  if (form.dataset.confirm && !confirm(form.dataset.confirm)) {
    event.preventDefault();
    return;
  }
  if (form.dataset.busy) {
    const button = form.querySelector("button");
    button.disabled = true;
    button.textContent = form.dataset.busy;
  }
});

const copy = document.getElementById("copy");
if (copy) {
  copy.addEventListener("click", async () => {
    const body = copy.form.elements.letter.value.trim();
    await navigator.clipboard.writeText(
      `Dear Hiring Manager,\n\n${body}\n\nSincerely,\n\n${copy.dataset.signature}\n`);
    copy.textContent = "Copied";
  });
}

// "+ New listing" lands with the cursor already in the box.
if (location.hash === "#listing") document.getElementById("listing")?.focus();
