document.addEventListener("DOMContentLoaded", function () {
  const headers = document.querySelectorAll(".model-header");

  headers.forEach((header) => {
    header.addEventListener("click", function () {
          const details = this.closest(".model-item").querySelector(".model-details");
          const button = this.querySelector(".toggle-icon");
          const icon = button.querySelector("i");

          if (details.style.display === "none" || !details.style.display) {
              details.style.display = "block";
              icon.classList.remove("fa-chevron-down");
              icon.classList.add("fa-chevron-up");
              button.textContent = "Less ";
              button.appendChild(icon);

          } else {
              details.style.display = "none";
              icon.classList.remove("fa-chevron-up");
              icon.classList.add("fa-chevron-down");
              button.textContent = "More ";
              button.appendChild(icon);

          }
      });
  });

  // ------------------------------------------------------------------ search
  // Substring ("contains") filter over the models of models_available.php, with
  // the same field, clear button and count as the glossary: the shared behaviour
  // is in assets/js/site_search.js, only what gets hidden is decided here.
  // A model matches on anything it carries - its name, its parameters, its
  // description or its references - so the collapsed "More" block is searchable
  // without opening it first.
  const searchModel = document.getElementById("search-model");
  if (searchModel && window.SiteSearch) {
    // read once: the list does not change after the page is rendered, and the
    // model name has to be kept aside because highlighting rewrites it
    const rows = Array.prototype.map.call(
      document.querySelectorAll(".models-list > li"),
      function (row) {
        const name = row.querySelector(".model-header strong");
        return {
          element: row,
          name: name,
          nameText: name ? name.textContent : "",
          haystack: SiteSearch.normalise(row.textContent)
        };
      }
    );

    SiteSearch.init({
      input: searchModel,
      clearButton: document.getElementById("search-model-clear"),
      countLabel: document.getElementById("search-model-count"),
      noResults: document.getElementById("models-no-results"),
      noun: "model",
      onFilter: function (query) {
        let matches = 0;
        rows.forEach(function (row) {
          const hit = query === "" || row.haystack.indexOf(query) !== -1;
          row.element.hidden = !hit;
          if (hit) {
            matches += 1;
            SiteSearch.highlight(row.name, row.nameText, query);
          }
        });
        return matches;
      }
    });
  }

});
