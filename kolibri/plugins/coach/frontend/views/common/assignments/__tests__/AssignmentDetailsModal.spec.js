import { render, screen, fireEvent } from '@testing-library/vue';
import { coreString } from 'kolibri/uiText/commonCoreStrings';
import makeStore from '../../../../__tests__/utils/makeStore';
import AssignmentDetailsModal from '../AssignmentDetailsModal';

// HACK to avoid having to mock this property's dependencies on vuex and vue router
AssignmentDetailsModal.computed.titleIsInvalidText = () => '';

const defaultProps = {
  assignment: {
    title: '',
    description: '',
    assignments: [],
    learner_ids: [],
    active: false,
  },
  assignmentType: 'lesson',
  classId: 'class_1',
  groups: [],
};

function renderComponent(props = {}, listeners = {}) {
  return render(AssignmentDetailsModal, {
    store: makeStore(),
    props: { ...defaultProps, ...props },
    listeners,
  });
}

describe('AssignmentDetailsModal', () => {
  it('in new assignment mode, if data is valid, makes a request after clicking submit', async () => {
    const submitListener = jest.fn();
    renderComponent({}, { submit: submitListener });
    const expected = {
      active: false,
      title: 'Lesson 1',
      description: 'The first lesson',
      assignments: [defaultProps.classId],
      learner_ids: [],
    };
    const textboxes = screen.getAllByRole('textbox');
    await fireEvent.update(textboxes[0], 'Lesson 1');
    await fireEvent.update(textboxes[1], 'The first lesson');
    await fireEvent.click(screen.getByRole('button', { name: coreString('saveChangesAction') }));
    expect(submitListener).toHaveBeenCalledWith(expected);
  });

  it('does not submit when form data is invalid', async () => {
    const continueListener = jest.fn();
    renderComponent({}, { continue: continueListener });
    await fireEvent.click(screen.getByRole('button', { name: coreString('saveChangesAction') }));
    expect(continueListener).not.toHaveBeenCalled();
  });

  it('if the name has changed, makes a request after clicking submit', async () => {
    const submitListener = jest.fn();
    renderComponent({}, { submit: submitListener });
    const expected = {
      ...defaultProps.assignment,
      title: 'Old Lesson V2',
    };
    const textboxes = screen.getAllByRole('textbox');
    await fireEvent.update(textboxes[0], 'Old Lesson V2');
    await fireEvent.click(screen.getByRole('button', { name: coreString('saveChangesAction') }));
    expect(submitListener).toHaveBeenCalledWith(expected);
  });

  it('if the description has changed, makes a request after clicking submit', async () => {
    const submitListener = jest.fn();
    renderComponent({}, { submit: submitListener });
    const expected = {
      ...defaultProps.assignment,
      description: 'Its da remix',
    };
    const textboxes = screen.getAllByRole('textbox');
    await fireEvent.update(textboxes[1], 'Its da remix');
    await fireEvent.click(screen.getByRole('button', { name: coreString('saveChangesAction') }));
    expect(submitListener).toHaveBeenCalledWith(expected);
  });
});
