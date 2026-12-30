document.addEventListener("DOMContentLoaded", function () {

    // =====================================
    // 1. SIDEBAR MENU COLLAPSE / EXPAND
    // =====================================

    const sectionButtons = document.querySelectorAll(".section-toggle");

    sectionButtons.forEach(function (button) {

        button.addEventListener("click", function () {

            const isExpanded =
                button.getAttribute("aria-expanded") === "true";

            button.setAttribute(
                "aria-expanded",
                String(!isExpanded)
            );

            const sectionLinks = button.nextElementSibling;

            if (sectionLinks) {
                sectionLinks.hidden = isExpanded;
            }

        });

    });


    // =====================================
    // 2. MOBILE SIDEBAR TOGGLE
    // =====================================

    const sidebar = document.getElementById("sidebar");

    const mobileMenuBtn =
        document.getElementById("mobileMenuBtn");

    if (sidebar && mobileMenuBtn) {

        mobileMenuBtn.addEventListener("click", function () {

            sidebar.classList.toggle("open");

        });


        // Close sidebar when clicking outside

        document.addEventListener("click", function (event) {

            const isMobile =
                window.matchMedia("(max-width: 760px)").matches;

            if (
                isMobile &&
                sidebar.classList.contains("open") &&
                !sidebar.contains(event.target) &&
                !mobileMenuBtn.contains(event.target)
            ) {

                sidebar.classList.remove("open");

            }

        });

    }


    // =====================================
    // 3. DASHBOARD MODULE SEARCH
    // =====================================

    const searchInput =
        document.getElementById("menuSearch");

    const moduleCards =
        document.querySelectorAll(".module-card");

    const emptySearch =
        document.getElementById("emptySearch");


    if (searchInput) {

        searchInput.addEventListener("input", function () {

            const searchValue =
                searchInput.value.trim().toLowerCase();

            let visibleCount = 0;

            moduleCards.forEach(function (card) {

                const cardText =
                    (
                        card.innerText +
                        " " +
                        (card.dataset.search || "")
                    ).toLowerCase();

                const isMatch =
                    cardText.includes(searchValue);

                card.hidden = !isMatch;

                if (isMatch) {
                    visibleCount++;
                }

            });


            // Show message if no module found

            if (emptySearch) {

                emptySearch.hidden =
                    visibleCount !== 0;

            }

        });

    }


    // =====================================
    // 4. ACTIVE SIDEBAR LINK
    // =====================================

    const currentPath = window.location.pathname;

    const sidebarLinks =
        document.querySelectorAll(".sidebar a");

    sidebarLinks.forEach(function (link) {

        const linkPath =
            new URL(link.href).pathname;

        if (linkPath === currentPath && linkPath !== "/") {

            link.classList.add("active");

        }

    });

});
