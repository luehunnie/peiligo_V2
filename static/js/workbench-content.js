function setupAttachments(chooser) {
    const select = document.getElementById('id_attachments');
    const list = document.querySelector('.plg-attachments');
    const add = document.querySelector('[data-attach]');

    function showFile(option) {
        const row = document.createElement('li');
        const remove = document.createElement('button');
        remove.type = 'button';
        remove.textContent = '移除';
        remove.setAttribute('aria-label', `移除 ${option.text}`);
        remove.addEventListener('click', () => {
            option.remove();
            row.remove();
            add.focus();
        });
        row.append(option.text, remove);
        list.append(row);
    }

    for (const option of select.selectedOptions) showFile(option);
    add.addEventListener('click', () => {
        chooser.openModal(({id, title}) => {
            const existing = Array.from(select.options).find(option => option.value === String(id));
            if (existing?.selected) return;
            const option = existing || new Option(title, id);
            if (!existing) select.add(option);
            option.selected = true;
            showFile(option);
        });
    });
}

// Draftail splits the current line even when the cursor is already between paragraphs.
function trimSplitLine(state, line) {
    if (line.getLength()) return state;
    const {ContentState, EditorState} = window.DraftJS;
    const blocks = state.getCurrentContent().getBlockMap().delete(line.getKey());
    return EditorState.push(state, ContentState.createFromBlockArray(blocks.toArray()), 'remove-range');
}

class EditorBody extends window.wagtailStreamField.blocks.StreamBlock {
    _createInsertionControl(element, options) {
        const control = super._createInsertionControl(element, options);
        const bar = control.element;
        bar.classList.add('plg-insert');
        bar.prepend(document.getElementById('body-insert').content.cloneNode(true));
        control.addButton.attr({'aria-label': '更多正文内容', title: '更多正文内容'});
        bar.querySelector('[data-paragraph]').addEventListener('click', () => {
            control.onRequestInsert(control.index, {type: 'paragraph'});
        });
        bar.querySelector('[data-image]').addEventListener('click', () => {
            this.blockDef.childBlockDefsByName.image.widget.openModal(image => {
                this.insertImage(control.index, image);
            });
        });
        return control;
    }

    insertImage(index, image) {
        const previous = this.children[index - 1];
        if (previous?.type === 'paragraph') {
            const state = previous.block.getState();
            const {stateBefore, stateAfter, shouldMoveCommentFn} = window.draftail.splitState(state);
            const before = stateBefore.getCurrentContent();
            const after = stateAfter.getCurrentContent();
            if (before.hasText() && after.hasText()) {
                this.splitBlock(
                    index - 1,
                    trimSplitLine(stateBefore, before.getLastBlock()),
                    trimSplitLine(stateAfter, after.getFirstBlock()),
                    shouldMoveCommentFn,
                );
            } else if (!state.getCurrentContent().hasText()) {
                index -= 1;
            }
        }
        const [, , id] = this._getChildDataForInsertion({type: 'image'});
        const child = this.insert({type: 'image', value: image, id}, index);
        child.element.scrollIntoView({block: 'nearest'});
    }
}

class EditorStreamBlock extends window.wagtailStreamField.blocks.StreamBlockDefinition {
    render(...args) {
        this.childBlockDefsByName.paragraph.widget.options.placeholder = '在这里写正文…';
        const attachment = this.childBlockDefsByName.attachment;
        if (attachment) setupAttachments(attachment.widget);
        return new EditorBody(this, ...args);
    }
}

class TeacherStreamBlock extends EditorStreamBlock {
    constructor(...args) {
        super(...args);
        // Keep the full definition for existing blocks and limit the insertion menu.
        this.groupedChildBlockDefs = this.groupedChildBlockDefs
            .map(([group, definitions]) => [group, definitions.filter(({ name }) => name !== 'table')])
            .filter(([, definitions]) => definitions.length);
    }
}

window.telepath.register('peiligo.AdminStreamBlock', EditorStreamBlock);
window.telepath.register('peiligo.TeacherStreamBlock', TeacherStreamBlock);

// Draftail delays writing the latest edit to its hidden input.
document.addEventListener('submit', (event) => {
    for (const input of event.target.querySelectorAll('#body-root input[type="hidden"]')) {
        input.draftailEditor?.saveState();
    }
});
