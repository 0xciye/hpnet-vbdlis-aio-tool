document.querySelectorAll('[data-copy]').forEach((button) => {
  button.addEventListener('click', async () => {
    await navigator.clipboard.writeText(button.dataset.copy);
    const original = button.textContent;
    button.textContent = 'Đã sao chép';
    setTimeout(() => { button.textContent = original; }, 1400);
  });
});

const menuButton = document.querySelector('.nav-toggle');
const menu = document.querySelector('#primary-nav');
if (menuButton && menu) {
  menuButton.addEventListener('click', () => {
    const open = menu.classList.toggle('open');
    menuButton.setAttribute('aria-expanded', String(open));
  });
  menu.querySelectorAll('a').forEach((link) => link.addEventListener('click', () => {
    menu.classList.remove('open');
    menuButton.setAttribute('aria-expanded', 'false');
  }));
}

const paymentPage = document.querySelector('[data-payment-page]');
if (paymentPage?.dataset.paymentStatus === 'PENDING') {
  const countdown = paymentPage.querySelector('[data-countdown]');
  const expiresAt = new Date(paymentPage.dataset.paymentExpires).getTime();
  const updateCountdown = () => {
    const remaining = Math.max(0, expiresAt - Date.now());
    const minutes = Math.floor(remaining / 60000);
    const seconds = Math.floor((remaining % 60000) / 1000);
    if (countdown) countdown.textContent = `${minutes}:${String(seconds).padStart(2, '0')}`;
    if (remaining === 0) location.reload();
  };
  updateCountdown();
  setInterval(updateCountdown, 1000);
  setInterval(async () => {
    const response = await fetch(`/api/v1/payments/${paymentPage.dataset.paymentToken}/status`, { cache: 'no-store' });
    if (response.ok && (await response.json()).status !== 'PENDING') location.reload();
  }, 3000);
}
