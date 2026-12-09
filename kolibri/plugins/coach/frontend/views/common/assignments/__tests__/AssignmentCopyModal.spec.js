import { Store } from 'vuex';
import { render, screen, fireEvent } from '@testing-library/vue';
import { coreString } from 'kolibri/uiText/commonCoreStrings';
import { coachStrings } from '../../commonCoachStrings';
import AssignmentCopyModal from '../AssignmentCopyModal';

const defaultProps = {
  modalTitle: '',
  copyExplanation: '',
  assignmentQuestion: '',
  classId: 'class_2',
  classList: [
    { id: 'class_1', name: 'Class One' },
    { id: 'class_2', name: 'Class Two' },
  ],
};

function renderComponent(props = {}, listeners = {}, groups = []) {
  jest.spyOn(AssignmentCopyModal.methods, 'getLearnerGroupsForClassroom').mockResolvedValue(groups);
  return render(AssignmentCopyModal, {
    store: new Store(),
    props: { ...defaultProps, ...props },
    listeners,
  });
}

describe('AssignmentCopyModal', () => {
  it('starts on the Select Classroom form', () => {
    renderComponent();
    expect(screen.getByRole('radiogroup')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: coreString('continueAction') })).toBeInTheDocument();
  });

  it('shows one radio button for each classroom', () => {
    renderComponent();
    const radios = screen.getAllByRole('radio');
    expect(radios).toHaveLength(2);
  });

  it('first classroom radio button is the current class and has special label', () => {
    renderComponent();
    const radios = screen.getAllByRole('radio');
    expect(radios[0]).toHaveAccessibleName('Class Two (current class)');
  });

  it('clicking continue on Select Classroom form goes to Select Learner Group form', async () => {
    const GROUP_NAME = 'group 1';
    const groups = [{ name: GROUP_NAME, id: 'group_1' }];
    renderComponent({}, {}, groups);
    await fireEvent.click(screen.getByRole('button', { name: coreString('continueAction') }));
    expect(await screen.findByText(GROUP_NAME)).toBeInTheDocument();
  });

  it('clicking submit on Select Learner Group form causes modal to emit a "submit" event', async () => {
    const submitListener = jest.fn();
    renderComponent({}, { submit: submitListener });
    await fireEvent.click(screen.getByRole('button', { name: coreString('continueAction') }));
    await fireEvent.click(
      await screen.findByRole('button', { name: coachStrings.$tr('copyAction') }),
    );
    expect(submitListener).toHaveBeenCalledWith('class_2', ['class_2'], []);
  });
});
