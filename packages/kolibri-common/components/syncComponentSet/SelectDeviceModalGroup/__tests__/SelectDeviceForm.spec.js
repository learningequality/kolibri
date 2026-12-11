import { render, screen, fireEvent, waitFor, within } from '@testing-library/vue';
import { createTranslator } from 'kolibri/utils/i18n';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { syncStrings } from 'kolibri-common/mixins/commonSyncElements';
import SelectDeviceForm from '../SelectDeviceForm';
import { fetchDevices, deleteDevice, updateConnectionStatus } from '../api';
import { ConnectionStatus, LocationTypes } from '../constants';

jest.mock('../api.js', () => ({
  fetchDevices: jest.fn(),
  deleteDevice: jest.fn().mockResolvedValue(),
  updateConnectionStatus: jest.fn(),
}));

const devices = [
  {
    id: '1',
    instance_id: '1',
    nickname: 'Available Server',
    device_name: 'Available Server',
    base_url: 'http://localhost:8000',
    application: 'kolibri',
    available: true,
    is_local: true,
    since_last_accessed: 0,
    subset_of_users_device: false,
    kolibri_version: '0.16.0',
  },
  {
    id: '2',
    instance_id: '2',
    nickname: 'Unavailable Server',
    device_name: 'Unavailable Server',
    base_url: 'http://localhost:8001',
    application: 'kolibri',
    available: false,
    is_local: true,
    since_last_accessed: 0,
    subset_of_users_device: false,
    kolibri_version: '0.16.0',
  },
  {
    id: '3',
    instance_id: '3',
    nickname: 'Content-less Server',
    device_name: 'Content-less Server',
    base_url: 'http://localhost:8001',
    application: 'kolibri',
    available: true,
    is_local: true,
    since_last_accessed: 0,
    subset_of_users_device: false,
    kolibri_version: '0.16.0',
  },
];

const staticDevices = devices.map(device => ({
  ...device,
  location_type: LocationTypes.STATIC,
}));

const dynamicDevices = devices.map(device => ({
  ...device,
  location_type: LocationTypes.DYNAMIC,
}));

const { noDeviceText$ } = createTranslator(SelectDeviceForm.name, SelectDeviceForm.$trs);
const savedDeviceAccessibleName = device => `${device.nickname} ${device.base_url}`;
const discoveredDeviceAccessibleName = device =>
  `${syncStrings.$tr('nameWithIdFragment', {
    name: device.device_name,
    id: device.id.slice(0, 4),
  })} ${device.base_url}`;

function renderComponent() {
  return render(SelectDeviceForm);
}

describe('SelectDeviceForm', () => {
  let fetchedDevices = [];

  beforeEach(() => {
    fetchedDevices = staticDevices.concat(dynamicDevices);

    fetchDevices.mockReset();
    fetchDevices.mockResolvedValue(fetchedDevices);

    deleteDevice.mockReset();
    deleteDevice.mockResolvedValue();

    updateConnectionStatus.mockReset();
    updateConnectionStatus.mockImplementation(device => {
      const updatedDevice = fetchedDevices.find(d => d.id === device.id);

      if (!updatedDevice) {
        return Promise.resolve({
          ...device,
          available: false,
          connection_status: ConnectionStatus.Unknown,
        });
      }

      return Promise.resolve(device);
    });
  });

  it('shows a radio button for each fetched device', async () => {
    renderComponent();

    await waitFor(() => {
      expect(screen.getAllByRole('radio')).toHaveLength(6);
    });

    const availableDeviceRadios = screen.getAllByRole('radio', {
      name: savedDeviceAccessibleName(devices[0]),
    });
    expect(availableDeviceRadios).toHaveLength(1);
    availableDeviceRadios.forEach(radio => {
      expect(radio).toHaveAccessibleName(savedDeviceAccessibleName(devices[0]));
    });

    expect(
      screen.getByRole('radio', { name: discoveredDeviceAccessibleName(devices[0]) }),
    ).toBeInTheDocument();
    expect(
      screen.getAllByRole('radio', {
        name: savedDeviceAccessibleName(devices[1]),
      }),
    ).toHaveLength(1);

    expect(
      screen.getByRole('radio', {
        name: discoveredDeviceAccessibleName(devices[1]),
      }),
    ).toBeInTheDocument();

    expect(
      screen.getByRole('radio', {
        name: discoveredDeviceAccessibleName(devices[2]),
      }),
    ).toBeInTheDocument();

    expect(screen.getByRole('button', { name: coreStrings.continueAction$() })).toBeEnabled();
  });

  it('shows an empty message if there are no devices', async () => {
    fetchDevices.mockResolvedValue([]);

    renderComponent();

    const dialog = screen.getByRole('dialog');
    await within(dialog).findByText(noDeviceText$());

    expect(within(dialog).queryAllByRole('radio')).toHaveLength(0);
    expect(screen.getByRole('button', { name: coreStrings.continueAction$() })).toBeDisabled();
  });

  it('disables unavailable devices and enables available devices', async () => {
    renderComponent();

    await waitFor(() => {
      expect(screen.getAllByRole('radio')).toHaveLength(6);
    });

    const availableRadios = screen.getAllByRole('radio', {
      name: savedDeviceAccessibleName(devices[0]),
    });
    availableRadios.forEach(radio => {
      expect(radio).toBeEnabled();
    });

    const unavailableRadios = screen.getAllByRole('radio', {
      name: savedDeviceAccessibleName(devices[1]),
    });
    unavailableRadios.forEach(radio => {
      expect(radio).toBeDisabled();
    });

    const contentLessRadios = screen.getAllByRole('radio', {
      name: discoveredDeviceAccessibleName(devices[2]),
    });
    contentLessRadios.forEach(radio => {
      expect(radio).toBeEnabled();
    });
  });

  it('emits a submit event with the selected device after continuing', async () => {
    const { emitted } = renderComponent();

    await waitFor(() => {
      expect(screen.getAllByRole('radio')).toHaveLength(6);
    });

    await fireEvent.click(
      screen.getByRole('radio', {
        name: discoveredDeviceAccessibleName(devices[2]),
      }),
    );

    await fireEvent.click(screen.getByRole('button', { name: coreStrings.continueAction$() }));

    await waitFor(() => {
      expect(emitted().submit[0][0].id).toBe('3');
    });
  });

  it('removes a saved device when its Remove control is clicked', async () => {
    const { emitted } = renderComponent();

    await waitFor(() => {
      expect(screen.getAllByRole('radio')).toHaveLength(6);
    });

    const removeControls = screen.getAllByText(coreStrings.removeAction$());

    expect(removeControls).toHaveLength(3);

    await fireEvent.click(removeControls[0]);

    await waitFor(() => {
      expect(deleteDevice).toHaveBeenCalledTimes(1);
      expect(deleteDevice).toHaveBeenCalledWith('1');
      expect(emitted().removed_address).toEqual([[]]);
      expect(
        screen.queryByRole('radio', {
          name: savedDeviceAccessibleName(devices[0]),
        }),
      ).not.toBeInTheDocument();
    });
  });

  it('shows a horizontal line when there are discovered devices', async () => {
    renderComponent();

    await waitFor(() => {
      expect(screen.getAllByRole('radio')).toHaveLength(6);
    });

    expect(screen.getByRole('separator')).toBeInTheDocument();
  });

  it('does not show a horizontal line when there are no discovered devices', async () => {
    fetchDevices.mockResolvedValue(staticDevices);

    renderComponent();

    await waitFor(() => {
      expect(screen.getAllByRole('radio')).toHaveLength(3);
    });

    expect(screen.queryByRole('separator')).not.toBeInTheDocument();
  });
});
