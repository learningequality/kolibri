const DEVICE_DATA_DEFAULTS = {
  baseurl: 'http://test-device',
  deviceName: 'test-device',
  instanceId: '1234',
};

export const currentDeviceData = jest.fn(() => DEVICE_DATA_DEFAULTS);
