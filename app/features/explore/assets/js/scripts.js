// The whole file is inert outside /explore: the asset registry serves it on
// every page, so each entry point checks for the search form first.
function on_explore_page() {
    return document.getElementById('filters') !== null;
}

document.addEventListener('DOMContentLoaded', () => {
    if (!on_explore_page()) return;
    send_query();
});

// Default value of every filter. A filter equal to its default is left out of
// the URL, so a plain /explore stays clean.
const FILTER_DEFAULTS = {
    query: '',
    publication_type: 'any',
    sorting: 'newest',
    author: '',
    date_from: '',
    date_to: '',
    dataset_type: 'any',
    task: 'any',
    language: 'any',
    metric: 'any',
    category: 'any',
};

// Filters that only apply to evaluation datasets.
const EVAL_FILTERS = ['task', 'language', 'metric', 'category'];

function eval_filters_apply() {
    return document.getElementById('dataset_type').value !== 'uvl';
}

function toggle_eval_filters() {
    document.getElementById('eval-filters').classList.toggle('d-none', !eval_filters_apply());
}

function eval_criteria() {
    // Hidden filters are left out of both the request and the URL.
    return Object.fromEntries(EVAL_FILTERS.map(key => [
        key,
        eval_filters_apply() ? document.getElementById(key).value : FILTER_DEFAULTS[key],
    ]));
}

// Selects the option matching a URL value; values the select does not offer are ignored.
function select_option(id, value) {
    const select = document.getElementById(id);
    const option = Array.from(select.options).find(opt => opt.value.toLowerCase() === value.trim().toLowerCase());
    if (option) {
        select.value = option.value;
    }
}

function selected_tags() {
    return Array.from(document.querySelector('#tags').selectedOptions).map(option => option.value);
}

function get_search_criteria() {
    return {
        query: document.querySelector('#query').value,
        publication_type: document.querySelector('#publication_type').value,
        sorting: document.querySelector('[name="sorting"]:checked').value,
        author: document.querySelector('#author').value,
        date_from: document.querySelector('#date_from').value,
        date_to: document.querySelector('#date_to').value,
        tags: selected_tags(),
        dataset_type: document.querySelector('#dataset_type').value,
        ...eval_criteria(),
    };
}

function build_search_params(criteria) {
    const params = new URLSearchParams();
    Object.keys(FILTER_DEFAULTS).forEach(key => {
        const value = (criteria[key] || '').trim();
        if (value !== '' && value !== FILTER_DEFAULTS[key]) {
            params.set(key, value);
        }
    });
    (criteria.tags || []).forEach(tag => params.append('tags', tag));
    return params;
}

function update_url(criteria) {
    const queryString = build_search_params(criteria).toString();
    const url = window.location.pathname + (queryString ? `?${queryString}` : '');
    window.history.replaceState(null, '', url);
}

function apply_url_params() {
    const params = new URLSearchParams(window.location.search);

    ['query', 'author', 'date_from', 'date_to'].forEach(key => {
        if (params.has(key)) {
            document.getElementById(key).value = params.get(key);
        }
    });

    ['publication_type', 'dataset_type', ...EVAL_FILTERS].forEach(key => {
        if (params.has(key)) {
            select_option(key, params.get(key));
        }
    });

    // An unknown value keeps the default: the search needs one option checked.
    const sorting = Array.from(document.querySelectorAll('[name="sorting"]'))
        .find(option => option.value === params.get('sorting'));
    if (sorting) {
        sorting.checked = true;
    }

    const tags = params.getAll('tags');
    Array.from(document.querySelector('#tags').options).forEach(option => {
        option.selected = tags.includes(option.value);
    });
}

function send_query() {

    console.log("send query...")

    document.getElementById('results').innerHTML = '';
    document.getElementById("results_not_found").style.display = "none";
    console.log("hide not found icon");

    const filters = document.querySelectorAll('#filters input, #filters select, #filters [type="radio"]');

    // Sequencing guard: each new query supersedes the previous one, so the
    // in-flight request is aborted before a new one starts. Only the latest
    // response can repaint the result list.
    let inFlightController = null;

    filters.forEach(filter => {
        // Selects and radios do not fire "input" on every browser (Chrome only
        // fires "change" for a programmatic option click), so both events run
        // the search. When a control fires both, the abort guard collapses
        // them into a single repaint.
        ['input', 'change'].forEach(eventType => filter.addEventListener(eventType, () => {
            toggle_eval_filters();

            const csrfToken = document.getElementById('csrf_token').value;

            const criteria = get_search_criteria();
            const searchCriteria = {csrf_token: csrfToken, ...criteria};

            // Keep the address bar in sync so the search can be shared.
            update_url(criteria);

            if (inFlightController !== null) {
                inFlightController.abort();
            }
            inFlightController = new AbortController();

            fetch('/explore', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify(searchCriteria),
                signal: inFlightController.signal,
            })
                .then(response => response.json())
                .then(data => {

                    console.log(data);
                    document.getElementById('results').innerHTML = '';

                    // results counter
                    const resultCount = data.length;
                    const resultText = resultCount === 1 ? 'dataset' : 'datasets';
                    document.getElementById('results_number').textContent = `${resultCount} ${resultText} found`;

                    if (resultCount === 0) {
                        console.log("show not found icon");
                        document.getElementById("results_not_found").style.display = "block";
                    } else {
                        document.getElementById("results_not_found").style.display = "none";
                    }


                    data.forEach(dataset => {
                        let card = document.createElement('div');
                        card.className = 'col-12';
                        card.innerHTML = `
                            <div class="card">
                                <div class="card-body">
                                    <div class="d-flex align-items-center justify-content-between">
                                        <h3><a href="${dataset.url}">${dataset.title}</a></h3>
                                        <div>
                                            <span class="badge bg-primary" style="cursor: pointer;" onclick="set_publication_type_as_query('${dataset.publication_type}')">${dataset.publication_type}</span>
                                        </div>
                                    </div>
                                    <p class="text-secondary">${formatDate(dataset.created_at)}</p>

                                    <div class="row mb-2">

                                        <div class="col-md-4 col-12">
                                            <span class=" text-secondary">
                                                Description
                                            </span>
                                        </div>
                                        <div class="col-md-8 col-12">
                                            <p class="card-text">${dataset.description}</p>
                                        </div>

                                    </div>

                                    <div class="row mb-2">

                                        <div class="col-md-4 col-12">
                                            <span class=" text-secondary">
                                                Authors
                                            </span>
                                        </div>
                                        <div class="col-md-8 col-12">
                                            ${dataset.authors.map(author => `
                                                <p class="p-0 m-0">${author.name}${author.affiliation ? ` (${author.affiliation})` : ''}${author.orcid ? ` (${author.orcid})` : ''}</p>
                                            `).join('')}
                                        </div>

                                    </div>

                                    <div class="row mb-2">

                                        <div class="col-md-4 col-12">
                                            <span class=" text-secondary">
                                                Tags
                                            </span>
                                        </div>
                                        <div class="col-md-8 col-12">
                                            ${dataset.tags.map(tag => `<span class="badge bg-primary me-1" style="cursor: pointer;" onclick="set_tag_as_query('${tag}')">${tag}</span>`).join('')}
                                        </div>

                                    </div>

                                    ${eval_summary(dataset)}

                                    <div class="row">

                                        <div class="col-md-4 col-12">

                                        </div>
                                        <div class="col-md-8 col-12">
                                            <a href="${dataset.url}" class="btn btn-outline-primary btn-sm" id="search" style="border-radius: 5px;">
                                                View dataset
                                            </a>
                                            <a href="/dataset/download/${dataset.id}" class="btn btn-outline-primary btn-sm" id="search" style="border-radius: 5px;">
                                                Download (${dataset.total_size_in_human_format})
                                            </a>
                                        </div>


                                    </div>

                                </div>
                            </div>
                        `;

                        document.getElementById('results').appendChild(card);
                    });
                })
                .catch(error => {
                    // Aborted requests are superseded queries, not failures.
                    if (error.name !== 'AbortError') {
                        throw error;
                    }
                });
        }));
    });
}

function escape_html(value) {
    const element = document.createElement('div');
    element.textContent = value;
    return element.innerHTML;
}

// Evaluation metadata of a result card; empty for UVL datasets.
function eval_summary(dataset) {
    const metadata = dataset.eval_meta_data;
    if (dataset.dataset_type !== 'eval' || !metadata) return '';

    const rows = [
        ['Task', [(metadata.task_type || '').replace(/_/g, ' ')]],
        ['Languages', metadata.languages],
        ['Metrics', metadata.evaluation_metrics],
        ['Categories', metadata.categories],
    ];
    return rows
        .filter(([, values]) => values.some(value => value))
        .map(([label, values]) => `
            <div class="row mb-2">
                <div class="col-md-4 col-12">
                    <span class="text-secondary">${label}</span>
                </div>
                <div class="col-md-8 col-12">${escape_html(values.join(', '))}</div>
            </div>
        `)
        .join('');
}

function formatDate(dateString) {
    const options = {day: 'numeric', month: 'long', year: 'numeric', hour: 'numeric', minute: 'numeric'};
    const date = new Date(dateString);
    return date.toLocaleString('en-US', options);
}

function set_tag_as_query(tagName) {
    // Clicking a tag badge adds it to the tag filter.
    const tagsSelect = document.getElementById('tags');
    const option = Array.from(tagsSelect.options).find(opt => opt.value.toLowerCase() === tagName.trim().toLowerCase());
    if (option) {
        option.selected = true;
        tagsSelect.dispatchEvent(new Event('change', {bubbles: true}));
    }
}

function set_publication_type_as_query(publicationType) {
    const publicationTypeSelect = document.getElementById('publication_type');
    for (let i = 0; i < publicationTypeSelect.options.length; i++) {
        if (publicationTypeSelect.options[i].text === publicationType.trim()) {
            // Set the value of the select to the value of the matching option
            publicationTypeSelect.value = publicationTypeSelect.options[i].value;
            break;
        }
    }
    publicationTypeSelect.dispatchEvent(new Event('input', {bubbles: true}));
}

// Guarded: the asset registry serves every feature's script on every page, so
// this file also loads where the explore form does not exist.
if (document.getElementById('clear-filters')) {
    document.getElementById('clear-filters').addEventListener('click', clearFilters);
}

function clearFilters() {

    // Reset the search query
    let queryInput = document.querySelector('#query');
    queryInput.value = "";
    // queryInput.dispatchEvent(new Event('input', {bubbles: true}));

    // Reset the publication type to its default value
    let publicationTypeSelect = document.querySelector('#publication_type');
    publicationTypeSelect.value = "any"; // replace "any" with whatever your default value is
    // publicationTypeSelect.dispatchEvent(new Event('input', {bubbles: true}));

    // Reset the dataset type and the evaluation filters
    ['dataset_type', ...EVAL_FILTERS].forEach(id => {
        document.getElementById(id).value = FILTER_DEFAULTS[id];
    });

    // Reset the author, date range and tag filters
    document.querySelector('#author').value = "";
    document.querySelector('#date_from').value = "";
    document.querySelector('#date_to').value = "";
    Array.from(document.querySelector('#tags').options).forEach(option => {
        option.selected = false;
    });

    // Reset the sorting option
    let sortingOptions = document.querySelectorAll('[name="sorting"]');
    sortingOptions.forEach(option => {
        option.checked = option.value == "newest"; // replace "default" with whatever your default value is
        // option.dispatchEvent(new Event('input', {bubbles: true}));
    });

    // Perform a new search with the reset filters
    queryInput.dispatchEvent(new Event('input', {bubbles: true}));
}

document.addEventListener('DOMContentLoaded', () => {

    if (!on_explore_page()) return;

    // Restore the filters carried by the URL (shared searches) and run the search.
    apply_url_params();
    document.getElementById('query').dispatchEvent(new Event('input', {bubbles: true}));
});
