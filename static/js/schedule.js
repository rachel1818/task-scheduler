/* ═══════════════════════════════════════════════════════════
   TASK SCHEDULER — schedule.js
   Schedule generation UX: spinner + submit handling
═══════════════════════════════════════════════════════════ */

document.addEventListener('DOMContentLoaded', function () {
  const form       = document.getElementById('schedule-form');
  const spinner    = document.getElementById('spinner');
  const generateBtn= document.getElementById('generate-btn');

  if (!form) return;

  form.addEventListener('submit', function (e) {
    // Show spinner and disable button immediately
    if (spinner)     spinner.style.display = 'flex';
    if (generateBtn) {
      generateBtn.disabled    = true;
      generateBtn.textContent = 'Generating...';
    }
    // Let the form submit naturally (no e.preventDefault)
    // The server processes and redirects back to GET /schedule
  });
});
