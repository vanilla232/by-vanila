document.documentElement.classList.add("js");

(() => {
  const header = document.querySelector("[data-header]");
  const navToggle = document.querySelector("[data-nav-toggle]");

  if (header && navToggle) {
    const navLabel = navToggle.querySelector(".sr-only");
    const setMenuState = (open) => {
      header.classList.toggle("nav-open", open);
      navToggle.setAttribute("aria-expanded", open ? "true" : "false");
      if (navLabel) {
        navLabel.textContent = open ? "Закрыть меню" : "Открыть меню";
      }
    };

    navToggle.addEventListener("click", () => {
      setMenuState(navToggle.getAttribute("aria-expanded") !== "true");
    });

    header.querySelectorAll("[data-nav] a").forEach((link) => {
      link.addEventListener("click", () => setMenuState(false));
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && header.classList.contains("nav-open")) {
        setMenuState(false);
        navToggle.focus();
      }
    });

    window.addEventListener("resize", () => {
      if (window.innerWidth > 900 && header.classList.contains("nav-open")) {
        setMenuState(false);
      }
    });
  }

  document.querySelectorAll("[data-flash-close]").forEach((button) => {
    button.addEventListener("click", () => {
      const flash = button.closest(".flash");
      if (flash) {
        flash.remove();
      }
    });
  });

  document.querySelectorAll("[data-password-toggle]").forEach((button) => {
    const input = document.getElementById(button.getAttribute("aria-controls"));
    if (!input) {
      return;
    }
    button.addEventListener("click", () => {
      const visible = input.type === "text";
      input.type = visible ? "password" : "text";
      button.textContent = visible ? "Показать" : "Скрыть";
    });
  });

  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!window.confirm(form.dataset.confirm)) {
        event.preventDefault();
      }
    });
  });

  document.querySelectorAll("[data-copy-link]").forEach((button) => {
    button.addEventListener("click", async () => {
      const original = button.textContent;
      try {
        await navigator.clipboard.writeText(window.location.href);
        button.textContent = "Ссылка скопирована";
        window.setTimeout(() => {
          button.textContent = original;
        }, 2200);
      } catch (error) {
        window.prompt("Скопируйте ссылку из поля:", window.location.href);
      }
    });
  });

  const reviewBody = document.querySelector("[data-review-body]");
  const reviewCount = document.querySelector("[data-review-count]");
  if (reviewBody && reviewCount) {
    const limit = Number(reviewBody.dataset.limit || 800);
    const updateCount = () => {
      reviewCount.textContent = `${reviewBody.value.length} / ${limit}`;
    };
    reviewBody.addEventListener("input", updateCount);
    updateCount();
  }

  const progress = document.querySelector("[data-scroll-progress]");
  if (progress) {
    const updateProgress = () => {
      const height = document.documentElement.scrollHeight - window.innerHeight;
      const value = height > 0 ? Math.min(100, (window.scrollY / height) * 100) : 0;
      progress.style.width = `${value}%`;
    };
    updateProgress();
    window.addEventListener("scroll", updateProgress, { passive: true });
    window.addEventListener("resize", updateProgress);
  }

  const revealItems = document.querySelectorAll("[data-reveal]");
  if ("IntersectionObserver" in window && revealItems.length) {
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-visible");
            observer.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.08 }
    );
    revealItems.forEach((item) => observer.observe(item));
  } else {
    revealItems.forEach((item) => item.classList.add("is-visible"));
  }
})();
