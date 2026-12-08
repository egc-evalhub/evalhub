var currentId = 0;
        var amount_authors = 0;

        function show_upload_dataset() {
            document.getElementById("upload_dataset").style.display = "block";
        }

        function generateIncrementalId() {
            return currentId++;
        }

        function addField(newAuthor, name, text, className = 'col-lg-6 col-12 mb-3') {
            let fieldWrapper = document.createElement('div');
            fieldWrapper.className = className;

            let label = document.createElement('label');
            label.className = 'form-label';
            label.for = name;
            label.textContent = text;

            let field = document.createElement('input');
            field.name = name;
            field.className = 'form-control';

            fieldWrapper.appendChild(label);
            fieldWrapper.appendChild(field);
            newAuthor.appendChild(fieldWrapper);
        }

        function addRemoveButton(newAuthor) {
            let buttonWrapper = document.createElement('div');
            buttonWrapper.className = 'col-12 mb-2';

            let button = document.createElement('button');
            button.textContent = 'Remove author';
            button.className = 'btn btn-danger btn-sm';
            button.type = 'button';
            button.addEventListener('click', function (event) {
                event.preventDefault();
                newAuthor.remove();
            });

            buttonWrapper.appendChild(button);
            newAuthor.appendChild(buttonWrapper);
        }

        function createAuthorBlock(idx, suffix) {
            let newAuthor = document.createElement('div');
            newAuthor.className = 'author row';
            newAuthor.style.cssText = "border:2px dotted #ccc;border-radius:10px;padding:10px;margin:10px 0; background-color: white";

            addField(newAuthor, `${suffix}authors-${idx}-name`, 'Name *');
            addField(newAuthor, `${suffix}authors-${idx}-affiliation`, 'Affiliation');
            addField(newAuthor, `${suffix}authors-${idx}-orcid`, 'ORCID');
            addRemoveButton(newAuthor);

            return newAuthor;
        }

        function check_title_and_description() {
            let titleInput = document.querySelector('input[name="title"]');
            let descriptionTextarea = document.querySelector('textarea[name="desc"]');

            titleInput.classList.remove("error");
            descriptionTextarea.classList.remove("error");
            clean_upload_errors();

            let titleLength = titleInput.value.trim().length;
            let descriptionLength = descriptionTextarea.value.trim().length;

            if (titleLength < 3) {
                write_upload_error("title must be of minimum length 3");
                titleInput.classList.add("error");
            }

            if (descriptionLength < 3) {
                write_upload_error("description must be of minimum length 3");
                descriptionTextarea.classList.add("error");
            }

            return (titleLength >= 3 && descriptionLength >= 3);
        }


        // Guarded: the asset registry serves this file on every page, and the
        // upload form only exists on /dataset/upload.
        if (document.getElementById('add_author')) {
            document.getElementById('add_author').addEventListener('click', function () {
                let authors = document.getElementById('authors');
                let newAuthor = createAuthorBlock(amount_authors++, "");
                authors.appendChild(newAuthor);
            });
        }


        document.addEventListener('click', function (event) {
            if (event.target && event.target.classList.contains('add_author_to_uvl')) {

                let authorsButtonId = event.target.id;
                let authorsId = authorsButtonId.replace("_button", "");
                let authors = document.getElementById(authorsId);
                let id = authorsId.replace("_form_authors", "")
                let newAuthor = createAuthorBlock(amount_authors, `feature_models-${id}-`);
                authors.appendChild(newAuthor);

            }
        });

        function show_loading() {
            document.getElementById("upload_button").style.display = "none";
            document.getElementById("loading").style.display = "block";
        }

        function hide_loading() {
            document.getElementById("upload_button").style.display = "block";
            document.getElementById("loading").style.display = "none";
        }

        function clean_upload_errors() {
            let upload_error = document.getElementById("upload_error");
            upload_error.innerHTML = "";
            upload_error.style.display = 'none';
        }

        function write_upload_error(error_message) {
            let upload_error = document.getElementById("upload_error");
            let alert = document.createElement('p');
            alert.style.margin = '0';
            alert.style.padding = '0';
            alert.textContent = 'Upload error: ' + error_message;
            upload_error.appendChild(alert);
            upload_error.style.display = 'block';
        }

        // ------------------------------------------------ EvalHub datasets

        function is_eval_upload() {
            const type = document.getElementById('dataset_type');
            return !!type && type.value === 'eval';
        }

        function expected_file_extension() {
            return is_eval_upload() ? 'jsonl' : 'uvl';
        }

        // The type cannot change while there are uploaded files of the current one.
        function lock_dataset_type(locked) {
            document.getElementById('dataset_type').disabled = locked;
        }

        function show_dataset_type_fields() {
            const isEval = is_eval_upload();
            document.getElementById('eval_fields').style.display = isEval ? 'block' : 'none';
            document.getElementById('files_heading').textContent = isEval ? 'Evaluation files (JSONL)' : 'UVL models';
        }

        function createEvalFileFields(filename, idx) {
            const container = document.createElement('div');
            container.className = 'eval_file_form row mt-2';

            const name = document.createElement('input');
            name.type = 'hidden';
            name.name = `jsonl_files-${idx}-jsonl_filename`;
            name.value = filename;

            const wrapper = document.createElement('div');
            wrapper.className = 'col-lg-6 col-12 mb-3';
            const label = document.createElement('label');
            label.className = 'form-label';
            label.textContent = 'Split';
            const split = document.createElement('select');
            split.name = `jsonl_files-${idx}-split`;
            split.className = 'form-control';
            split.appendChild(document.getElementById('eval_split_options').content.cloneNode(true));

            wrapper.appendChild(label);
            wrapper.appendChild(split);
            container.appendChild(name);
            container.appendChild(wrapper);
            return container;
        }

        function describe_file_error(file, response) {
            if (!is_eval_upload()) return 'UVL not valid: ' + file.name;
            const errors = (response && response.errors) || [];
            return ['JSONL not valid: ' + file.name].concat(errors.slice(0, 5)).join('\n');
        }

        // The server answers with a text, or with the form errors as {field: [messages]}.
        function describe_upload_error(message) {
            if (typeof message === 'string') return message;
            const texts = [];
            (function collect(value, field) {
                if (typeof value === 'string') texts.push(`${field}: ${value}`);
                else if (value) Object.entries(value).forEach(([key, item]) => collect(item, isNaN(key) ? key : field));
            })(message, '');
            return texts.join('; ');
        }

        window.onload = function () {

            // Everything below wires the upload form, which only exists on
            // /dataset/upload. The asset registry loads this file everywhere.
            if (!document.getElementById('upload_button')) return;

            test_zenodo_connection();

            document.getElementById('dataset_type').addEventListener('change', show_dataset_type_fields);
            show_dataset_type_fields();

            document.getElementById('upload_button').addEventListener('click', function () {

                clean_upload_errors();
                show_loading();

                // check title and description
                let check = check_title_and_description();

                if (check) {
                    // process data form
                    const formData = {};

                    ["basic_info_form", "uploaded_models_form"].forEach((formId) => {
                        const form = document.getElementById(formId);
                        const inputs = form.querySelectorAll('input, select, textarea');
                        inputs.forEach(input => {
                            if (input.name) {
                                formData[input.name] = formData[input.name] || [];
                                formData[input.name].push(input.value);
                            }
                        });
                    });

                    let formDataJson = JSON.stringify(formData);
                    console.log(formDataJson);

                    const csrfToken = document.getElementById('csrf_token').value;
                    const formUploadData = new FormData();
                    formUploadData.append('csrf_token', csrfToken);

                    for (let key in formData) {
                        if (formData.hasOwnProperty(key)) {
                            formUploadData.set(key, formData[key]);
                        }
                    }

                    let checked_orcid = true;
                    if (Array.isArray(formData.author_orcid)) {
                        for (let orcid of formData.author_orcid) {
                            orcid = orcid.trim();
                            if (orcid !== '' && !isValidOrcid(orcid)) {
                                hide_loading();
                                write_upload_error("ORCID value does not conform to valid format: " + orcid);
                                checked_orcid = false;
                                break;
                            }
                        }
                    }


                    let checked_name = true;
                    if (Array.isArray(formData.author_name)) {
                        for (let name of formData.author_name) {
                            name = name.trim();
                            if (name === '') {
                                hide_loading();
                                write_upload_error("The author's name cannot be empty");
                                checked_name = false;
                                break;
                            }
                        }
                    }


                    if (checked_orcid && checked_name) {
                        fetch('/dataset/upload', {
                            method: 'POST',
                            body: formUploadData
                        })
                            .then(response => {
                                if (response.ok) {
                                    console.log('Dataset sent successfully');
                                    response.json().then(data => {
                                        console.log(data.message);
                                        window.location.href = "/dataset/list";
                                    });
                                } else {
                                    response.json().then(data => {
                                        console.error('Error: ' + data.message);
                                        hide_loading();

                                        write_upload_error(describe_upload_error(data.message));

                                    });
                                }
                            })
                            .catch(error => {
                                console.error('Error in POST request:', error);
                            });
                    }


                } else {
                    hide_loading();
                }


            });
        };


        function isValidOrcid(orcid) {
            let orcidRegex = /^\d{4}-\d{4}-\d{4}-\d{4}$/;
            return orcidRegex.test(orcid);
        }


        // ------------------------------------------------ Dataset versions

        async function versionRequest(url, options = {}) {
            const response = await fetch(url, options);
            let data;
            try {
                data = await response.json();
            } catch (_error) {
                data = {message: 'The server returned an invalid response.'};
            }
            if (!response.ok) {
                const error = new Error(data.message || 'The request could not be completed.');
                error.details = data.errors || [];
                throw error;
            }
            return data;
        }

        function versionErrorText(error) {
            return [error.message].concat(error.details || []).join(' ');
        }

        function showVersionManagerMessage(message, type) {
            const alert = document.getElementById('version_manager_message');
            if (!alert) return;
            alert.className = `alert alert-${type}`;
            alert.textContent = message;
        }

        function setVersionButtonBusy(button, busy, busyText) {
            if (!button) return;
            if (busy) {
                button.dataset.originalText = button.innerHTML;
                button.textContent = busyText;
                button.disabled = true;
            } else {
                button.innerHTML = button.dataset.originalText || button.innerHTML;
                button.disabled = false;
                feather.replace();
            }
        }

        document.addEventListener('DOMContentLoaded', function () {
            const createForm = document.getElementById('create_version_form');
            if (createForm) {
                createForm.addEventListener('submit', async function (event) {
                    event.preventDefault();
                    const button = createForm.querySelector('button[type="submit"]');
                    const errorBox = document.getElementById('create_version_error');
                    errorBox.classList.add('d-none');
                    setVersionButtonBusy(button, true, 'Creating draft...');
                    try {
                        const datasetId = createForm.dataset.datasetId;
                        const data = await versionRequest(`/dataset/${datasetId}/versions/draft`, {
                            method: 'POST',
                            headers: {'Content-Type': 'application/json'},
                            body: JSON.stringify({
                                base_version: Number(createForm.dataset.baseVersion),
                                changelog: document.getElementById('version_changelog_input').value.trim()
                            })
                        });
                        window.location.href = `/dataset/${datasetId}/versions/${data.version.version_number}/view`;
                    } catch (error) {
                        errorBox.textContent = versionErrorText(error);
                        errorBox.classList.remove('d-none');
                        setVersionButtonBusy(button, false);
                    }
                });
            }

            const manager = document.getElementById('version_manager');
            if (!manager) return;
            const datasetId = manager.dataset.datasetId;
            const versionNumber = manager.dataset.versionNumber;
            const filesUrl = `/dataset/${datasetId}/versions/${versionNumber}/files`;

            const addForm = document.getElementById('add_version_file_form');
            addForm.addEventListener('submit', async function (event) {
                event.preventDefault();
                const button = addForm.querySelector('button[type="submit"]');
                setVersionButtonBusy(button, true, 'Adding...');
                try {
                    const formData = new FormData(addForm);
                    const data = await versionRequest(filesUrl, {method: 'POST', body: formData});
                    showVersionManagerMessage(data.message, 'success');
                    window.location.reload();
                } catch (error) {
                    showVersionManagerMessage(versionErrorText(error), 'danger');
                    setVersionButtonBusy(button, false);
                }
            });

            manager.querySelectorAll('[data-version-file-replace]').forEach(function (input) {
                input.addEventListener('change', async function () {
                    if (!input.files.length) return;
                    const formData = new FormData();
                    formData.append('file', input.files[0]);
                    showVersionManagerMessage(`Replacing ${input.files[0].name}...`, 'info');
                    try {
                        const data = await versionRequest(`${filesUrl}/${input.dataset.fileId}/replace`, {
                            method: 'POST',
                            body: formData
                        });
                        showVersionManagerMessage(data.message, 'success');
                        window.location.reload();
                    } catch (error) {
                        showVersionManagerMessage(versionErrorText(error), 'danger');
                        input.value = '';
                    }
                });
            });

            manager.querySelectorAll('[data-version-file-remove]').forEach(function (button) {
                button.addEventListener('click', async function () {
                    if (!window.confirm(`Remove ${button.dataset.fileName} from this draft?`)) return;
                    setVersionButtonBusy(button, true, 'Removing...');
                    try {
                        const data = await versionRequest(`${filesUrl}/${button.dataset.fileId}`, {method: 'DELETE'});
                        showVersionManagerMessage(data.message, 'success');
                        window.location.reload();
                    } catch (error) {
                        showVersionManagerMessage(versionErrorText(error), 'danger');
                        setVersionButtonBusy(button, false);
                    }
                });
            });

            const publishButton = document.getElementById('publish_version_button');
            publishButton.addEventListener('click', async function () {
                if (!window.confirm(`Publish version ${versionNumber}? Its files cannot be changed afterwards.`)) return;
                setVersionButtonBusy(publishButton, true, 'Publishing...');
                try {
                    const data = await versionRequest(
                        `/dataset/${datasetId}/versions/${versionNumber}/publish`,
                        {method: 'POST'}
                    );
                    showVersionManagerMessage(data.message, 'success');
                    window.location.href = `/dataset/${datasetId}/versions/${versionNumber}/view`;
                } catch (error) {
                    showVersionManagerMessage(versionErrorText(error), 'danger');
                    setVersionButtonBusy(publishButton, false);
                }
            });
        });
