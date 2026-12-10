import { render, screen, fireEvent } from '@testing-library/vue';
import { coreString } from 'kolibri/uiText/commonCoreStrings';
import AssignmentDeleteModal from '../AssignmentDeleteModal';

const defaultProps = {
  modalTitle: '',
  modalDescription: '',
};

function renderComponent(props = {}, listeners = {}) {
  return render(AssignmentDeleteModal, {
    props: { ...defaultProps, ...props },
    listeners,
  });
}

describe('AssignmentDeleteModal', () => {
  it('clicking delete causes a "submit" event to be emitted', async () => {
    const submitListener = jest.fn();
    renderComponent({}, { submit: submitListener });
    await fireEvent.click(screen.getByRole('button', { name: coreString('deleteAction') }));
    expect(submitListener).toHaveBeenCalled();
  });

  it('clicking cancel causes a "cancel" event to be emitted', async () => {
    const cancelListener = jest.fn();
    renderComponent({}, { cancel: cancelListener });
    await fireEvent.click(screen.getByRole('button', { name: coreString('cancelAction') }));
    expect(cancelListener).toHaveBeenCalled();
  });
});
