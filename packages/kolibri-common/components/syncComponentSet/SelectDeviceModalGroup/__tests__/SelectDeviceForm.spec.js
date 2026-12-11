import { render, screen, fireEvent, waitFor } from '@testing-library/vue';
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

    expect(
      screen.getAllByRole('radio', { name: /Available Server/ })[0],
    ).toBeInTheDocument();

    expect(screen.getAllByText('http://localhost:8000')).toHaveLength(2);

    expect(
      screen.getByRole('button', { name: 'Continue' }),
    ).toBeEnabled();
  });

  it('shows an empty message if there are no devices', async () => {
    fetchDevices.mockResolvedValue([]);

    renderComponent();

    expect(
      await screen.findByText('There are no devices yet'),
    ).toBeInTheDocument();

    expect(screen.queryAllByRole('radio')).toHaveLength(0);
    expect(screen.getByRole('button', { name: 'Continue' })).toBeDisabled();
  });

  it('disables unavailable devices and enables available devices', async () => {
    renderComponent();

    await waitFor(() => {
      expect(screen.getAllByRole('radio')).toHaveLength(6);
    });

    expect(
      screen.getAllByRole('radio', { name: /Available Server/ })[0],
    ).toBeEnabled();

    expect(
      screen.getAllByRole('radio', { name: /Unavailable Server/ })[0],
    ).toBeDisabled();

    expect(
      screen.getAllByRole('radio', { name: /Content-less Server/ })[0],
    ).toBeEnabled();
  });

  it('emits a submit event with the selected device after continuing', async () => {
    const { emitted } = renderComponent();

    await waitFor(() => {
      expect(screen.getAllByRole('radio')).toHaveLength(6);
    });

    updateConnectionStatus.mockResolvedValue(staticDevices[0]);

    await fireEvent.click(screen.getByRole('button', { name: 'Continue' }));

    await waitFor(() => {
      expect(emitted().submit[0][0].id).toBe('1');
    });
  });

  it('removes a saved device when its Remove control is clicked', async () => {
    const { emitted } = renderComponent();

    await waitFor(() => {
      expect(screen.getAllByRole('radio')).toHaveLength(6);
    });

    const removeControls = screen.getAllByText('Remove');

    expect(removeControls).toHaveLength(3);

    await fireEvent.click(removeControls[0]);

    await waitFor(() => {
      expect(deleteDevice).toHaveBeenCalledTimes(1);
      expect(deleteDevice).toHaveBeenCalledWith('1');
      expect(emitted().removed_address).toEqual([[]]);
    });
  });

  it('shows a horizontal line when there are discovered devices', async () => {
    const { container } = renderComponent();

    await waitFor(() => {
      expect(screen.getAllByRole('radio')).toHaveLength(6);
    });

    expect(container.querySelector('hr')).toBeInTheDocument();
  });

  it('does not show a horizontal line when there are no discovered devices', async () => {
    fetchDevices.mockResolvedValue(staticDevices);

    const { container } = renderComponent();

    await waitFor(() => {
      expect(screen.getAllByRole('radio')).toHaveLength(3);
    });

    expect(container.querySelector('hr')).not.toBeInTheDocument();
  });
});
