import { Store } from 'vuex';
import { render, screen, fireEvent } from '@testing-library/vue';
import { coreString } from 'kolibri/uiText/commonCoreStrings';
import LearnerGroupResource from 'kolibri-common/apiResources/LearnerGroupResource';
import { coachStrings } from '../../commonCoachStrings';
import AssignmentCopyModal from '../AssignmentCopyModal';

jest.mock('kolibri-common/apiResources/LearnerGroupResource', () => ({
  list: jest.fn(),
}));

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

function renderComponent(props = {}, listeners = {}) {
  return render(AssignmentCopyModal, {
    store: new Store(),
    props: { ...defaultProps, ...props },
    listeners,
  });
}

describe('AssignmentCopyModal', () => {
  beforeEach(() => {
    LearnerGroupResource.list.mockResolvedValue([]);
  });

  it('starts on the Select Classroom form', () => {
    renderComponent();
    expect(screen.getByRole('button', { name: coreString('continueAction') })).toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: coachStrings.$tr('copyAction') }),
    ).not.toBeInTheDocument();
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
    LearnerGroupResource.list.mockResolvedValue(groups);
    renderComponent();
    await fireEvent.click(screen.getByRole('button', { name: coreString('continueAction') }));
    expect(await screen.findByRole('checkbox', { name: GROUP_NAME })).toBeInTheDocument();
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
