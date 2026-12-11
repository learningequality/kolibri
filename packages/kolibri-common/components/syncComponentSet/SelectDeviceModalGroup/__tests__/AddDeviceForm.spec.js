import { render, screen, fireEvent, within } from '@testing-library/vue';
import { createTranslator } from 'kolibri/utils/i18n';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { ERROR_CONSTANTS } from 'kolibri/constants';
import AddDeviceForm from '../AddDeviceForm';
import { createDevice } from '../api';

jest.mock('../api', () => ({
  createDevice: jest.fn(),
}));

const {
  addressLabel$,
  errorCouldNotConnect$,
  errorInvalidAddress$,
  nameLabel$,
  submitButtonLabel$,
} = createTranslator(AddDeviceForm.name, AddDeviceForm.$trs);

const NETWORK_ADDRESS = 'home.network';
const DEVICE_NAME = 'Home Network';

function renderComponent() {
  return render(AddDeviceForm);
}

async function fillForm() {
  await fireEvent.update(screen.getByLabelText(addressLabel$()), NETWORK_ADDRESS);
  await fireEvent.update(screen.getByLabelText(nameLabel$()), DEVICE_NAME);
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
    await fireEvent.click(screen.getByRole('button', { name: submitButtonLabel$() }));

    const dialog = screen.getByRole('dialog');
    await within(dialog).findByText(errorCouldNotConnect$());
    expect(dialog).toHaveTextContent(errorCouldNotConnect$());
  });

  it('shows an error if the network address format is invalid', async () => {
    createDevice.mockRejectedValue({
      response: {
        data: [{ id: ERROR_CONSTANTS.INVALID_NETWORK_LOCATION_FORMAT }],
      },
    });

    renderComponent();
    await fillForm();
    await fireEvent.click(screen.getByRole('button', { name: submitButtonLabel$() }));

    const dialog = screen.getByRole('dialog');
    await within(dialog).findByText(errorInvalidAddress$());
    expect(dialog).toHaveTextContent(errorInvalidAddress$());
  });

  it('does not emit an added_address event if address and name are not provided', async () => {
    const { emitted } = renderComponent();

    const address = screen.getByLabelText(addressLabel$());
    const name = screen.getByLabelText(nameLabel$());
    await fireEvent.focus(address);
    await fireEvent.focus(name);
    await fireEvent.click(screen.getByRole('button', { name: submitButtonLabel$() }));

    expect(screen.getByTestId('address-field')).toHaveTextContent(
      coreStrings.requiredFieldError$(),
    );
    expect(screen.getByTestId('name-field')).toHaveTextContent(coreStrings.requiredFieldError$());
    expect(createDevice).not.toHaveBeenCalled();
    expect(emitted().added_address).toBeUndefined();
  });

  it('emits an added_address event if adding the address is successful', async () => {
    createDevice.mockResolvedValue({ id: '123' });

    const { emitted } = renderComponent();
    await fillForm();
    await fireEvent.click(screen.getByRole('button', { name: submitButtonLabel$() }));

    expect(createDevice).toHaveBeenCalledWith({
      base_url: NETWORK_ADDRESS,
      nickname: DEVICE_NAME,
    });
    expect(emitted().added_address).toEqual([['123']]);
  });
});
