import { render, screen, fireEvent } from '@testing-library/vue';
import { ERROR_CONSTANTS } from 'kolibri/constants';
import AddDeviceForm from '../AddDeviceForm';
import { createDevice } from '../api';

jest.mock('../api', () => ({
  createDevice: jest.fn(),
}));

function renderComponent() {
  return render(AddDeviceForm);
}

async function fillForm() {
  await fireEvent.update(
    screen.getByLabelText('Full network address'),
    'home.network',
  );
  await fireEvent.update(screen.getByLabelText('Name'), 'Home Network');
}

describe('AddDeviceForm', () => {
  beforeEach(() => {
    createDevice.mockReset();
  });

  it('shows an error if the network address cannot be reached', async () => {
    createDevice.mockRejectedValue({
      response: {
        data: [{ id: ERROR_CONSTANTS.NETWORK_LOCATION_NOT_FOUND }],
      },
    });

    renderComponent();
    await fillForm();
    await fireEvent.click(screen.getByRole('button', { name: 'Add' }));

    expect(
      await screen.findByText('Could not connect to this device'),
    ).toBeInTheDocument();
  });

  it('shows an error if the network address format is invalid', async () => {
    createDevice.mockRejectedValue({
      response: {
        data: [{ id: ERROR_CONSTANTS.INVALID_NETWORK_LOCATION_FORMAT }],
      },
    });

    renderComponent();
    await fillForm();
    await fireEvent.click(screen.getByRole('button', { name: 'Add' }));

    expect(
      await screen.findByText(
        'Please enter a valid IP address, URL, or hostname',
      ),
    ).toBeInTheDocument();
  });

  it('does not emit an added_address event if address and name are not provided', async () => {
    const { emitted } = renderComponent();

    await fireEvent.click(screen.getByRole('button', { name: 'Add' }));
    expect(createDevice).not.toHaveBeenCalled();
    expect(emitted().added_address).toBeUndefined();
  });

  it('emits an added_address event if adding the address is successful', async () => {
    createDevice.mockResolvedValue({ id: '123' });

    const { emitted } = renderComponent();
    await fillForm();
    await fireEvent.click(screen.getByRole('button', { name: 'Add' }));

    expect(emitted().added_address).toEqual([['123']]);
  });
});
