/* ============================================================
   ResumeCareerAI — main.js  |  Stage 2
   ============================================================ */

document.addEventListener('DOMContentLoaded', function () {

    // ── Navbar scroll effect ─────────────────────────────────
    const navbar = document.getElementById('mainNavbar');
    if (navbar) {
        const onScroll = () => {
            navbar.classList.toggle('scrolled', window.scrollY > 20);
        };
        window.addEventListener('scroll', onScroll, { passive: true });
    }

    // ── Navbar active link ───────────────────────────────────
    const currentPath = window.location.pathname;
    document.querySelectorAll('.rca-nav-link').forEach(link => {
        if (link.getAttribute('href') === currentPath) {
            link.classList.add('active');
        }
    });

    // ── Sidebar toggle (mobile) ──────────────────────────────
    const sidebar   = document.getElementById('rcaSidebar');
    const overlay   = document.getElementById('sidebarOverlay');
    const toggleBtn = document.getElementById('sidebarToggleBtn');

    function openSidebar() {
        if (!sidebar) return;
        sidebar.classList.add('open');
        overlay && overlay.classList.add('open');
        document.body.style.overflow = 'hidden';
    }
    function closeSidebar() {
        if (!sidebar) return;
        sidebar.classList.remove('open');
        overlay && overlay.classList.remove('open');
        document.body.style.overflow = '';
    }

    toggleBtn && toggleBtn.addEventListener('click', openSidebar);
    overlay   && overlay.addEventListener('click', closeSidebar);
    window.addEventListener('resize', () => { if (window.innerWidth >= 992) closeSidebar(); });

    // ── Flash message auto-dismiss (5 s) ─────────────────────
    const flashContainer = document.getElementById('flashContainer');
    if (flashContainer) {
        setTimeout(() => {
            flashContainer.style.transition = 'opacity 0.5s ease';
            flashContainer.style.opacity = '0';
            setTimeout(() => flashContainer.remove(), 500);
        }, 5000);
    }

    // ── How It Works tab switcher ────────────────────────────
    document.querySelectorAll('.how-tab-btn').forEach(btn => {
        btn.addEventListener('click', function () {
            const target = this.dataset.target;
            document.querySelectorAll('.how-tab-btn').forEach(b => b.classList.remove('active'));
            document.querySelectorAll('.how-steps').forEach(s => s.classList.remove('active'));
            this.classList.add('active');
            const el = document.getElementById(target);
            if (el) el.classList.add('active');
        });
    });

    // ── Stat counter animation ───────────────────────────────
    function animateCounter(el) {
        const target = parseFloat(el.dataset.target);
        const suffix = el.dataset.suffix || '';
        const duration = 1800;
        const step = 16;
        const increment = target / (duration / step);
        let current = 0;

        const timer = setInterval(() => {
            current += increment;
            if (current >= target) {
                current = target;
                clearInterval(timer);
            }
            el.textContent = (Number.isInteger(target) ? Math.floor(current) : current.toFixed(1)) + suffix;
        }, step);
    }

    const counters = document.querySelectorAll('[data-target]');
    if (counters.length) {
        const observer = new IntersectionObserver(entries => {
            entries.forEach(entry => {
                if (entry.isIntersecting) {
                    animateCounter(entry.target);
                    observer.unobserve(entry.target);
                }
            });
        }, { threshold: 0.5 });
        counters.forEach(c => observer.observe(c));
    }

    // ── Smooth scroll for anchor links ───────────────────────
    document.querySelectorAll('a[href^="#"]').forEach(anchor => {
        anchor.addEventListener('click', function (e) {
            const target = document.querySelector(this.getAttribute('href'));
            if (target) {
                e.preventDefault();
                target.scrollIntoView({ behavior: 'smooth' });
            }
        });
    });

});
