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
