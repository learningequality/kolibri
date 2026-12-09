import { render, screen, fireEvent } from '@testing-library/vue';
import { coreString } from 'kolibri/uiText/commonCoreStrings';
import { coachStrings } from '../../commonCoachStrings';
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
    props: {
      ...defaultProps,
      ...props,
      assignment: {
        ...defaultProps.assignment,
        assignments: [...defaultProps.assignment.assignments],
        learner_ids: [...defaultProps.assignment.learner_ids],
        ...(props.assignment || {}),
      },
    },
    listeners,
  });
}

describe('AssignmentDetailsModal', () => {
  afterEach(() => {
    AssignmentDetailsModal.computed.titleIsInvalidText = () => '';
  });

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
    await fireEvent.update(
      screen.getByRole('textbox', { name: coachStrings.titleLabel$() }),
      'Lesson 1',
    );
    await fireEvent.update(
      screen.getByRole('textbox', { name: coachStrings.descriptionLabel$() }),
      'The first lesson',
    );
    await fireEvent.click(screen.getByRole('button', { name: coreString('saveChangesAction') }));
    expect(submitListener).toHaveBeenCalledWith(expected);
  });

  it('does not submit when form data is invalid', async () => {
    AssignmentDetailsModal.computed.titleIsInvalidText = () => 'Title is invalid';
    const submitListener = jest.fn();
    renderComponent({}, { submit: submitListener });
    await fireEvent.click(screen.getByRole('button', { name: coreString('saveChangesAction') }));
    expect(submitListener).not.toHaveBeenCalled();
  });

  it('if the name has changed, makes a request after clicking submit', async () => {
    const submitListener = jest.fn();
    renderComponent({}, { submit: submitListener });
    const expected = {
      ...defaultProps.assignment,
      assignments: [defaultProps.classId],
      title: 'Old Lesson V2',
    };
    await fireEvent.update(
      screen.getByRole('textbox', { name: coachStrings.titleLabel$() }),
      'Old Lesson V2',
    );
    await fireEvent.click(screen.getByRole('button', { name: coreString('saveChangesAction') }));
    expect(submitListener).toHaveBeenCalledWith(expected);
  });

  it('if the description has changed, makes a request after clicking submit', async () => {
    const submitListener = jest.fn();
    renderComponent({}, { submit: submitListener });
    const expected = {
      ...defaultProps.assignment,
      assignments: [defaultProps.classId],
      description: 'Its da remix',
    };
    await fireEvent.update(
      screen.getByRole('textbox', { name: coachStrings.descriptionLabel$() }),
      'Its da remix',
    );
    await fireEvent.click(screen.getByRole('button', { name: coreString('saveChangesAction') }));
    expect(submitListener).toHaveBeenCalledWith(expected);
  });
});
