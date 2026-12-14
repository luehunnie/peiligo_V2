class TeacherStreamBlock extends window.wagtailStreamField.blocks.StreamBlockDefinition {
    constructor(...args) {
        super(...args);
        // Keep the full definition for existing blocks and limit the insertion menu.
        this.groupedChildBlockDefs = this.groupedChildBlockDefs
            .map(([group, definitions]) => [group, definitions.filter(({ name }) => name !== 'table')])
            .filter(([, definitions]) => definitions.length);
    }
}

window.telepath.register('peiligo.TeacherStreamBlock', TeacherStreamBlock);

// Draftail delays writing the latest edit to its hidden input.
document.addEventListener('submit', (event) => {
    for (const input of event.target.querySelectorAll('#body-root input[type="hidden"]')) {
        input.draftailEditor?.saveState();
    }
});
