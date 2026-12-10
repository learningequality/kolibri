import { computed } from 'vue';
import { render, screen, fireEvent } from '@testing-library/vue';
import MergeDifferentAccounts from '../index.vue';
import * as useRemoteFacility from '../../../../composables/useRemoteFacility';
import { remoteFacilityUsers } from '../../../../composables/useRemoteFacility';

const sendMachineEvent = jest.fn();

jest.mock('../../../../composables/useRemoteFacility');
useRemoteFacility.remoteFacilityUsers.mockResolvedValue({
  users: [{ username: 'other_user', id: null }],
});

function renderComponent({ targetFacility, targetAccount, fullname, username } = {}) {
  render(MergeDifferentAccounts, {
    provide: {
      changeFacilityService: {
        send: sendMachineEvent,
        state: { value: 'requireAccountCreds' },
      },
      state: computed(() => ({
        targetFacility,
        targetAccount,
        fullname,
        username,
      })),
    },
  });
}

describe(`ChangeFacility/MergeAccountDialog`, () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it(`smoke test`, () => {
    renderComponent();
    expect(screen.getByRole('heading', { name: /merge accounts/i })).toBeInTheDocument();
  });

  it(`Show correct info`, () => {
    renderComponent({
      targetFacility: { name: 'Test Facility' },
      fullname: 'Test User 1',
      username: 'test1',
      targetAccount: { username: 'test2' },
    });
    expect(screen.getByTestId('fullName').textContent).toEqual('Test User 1');
    expect(screen.getByTestId('username').textContent).toEqual('test1');
  });

  it(`clicking continue button trigger the function to check if the user exists in the target facility`, () => {
    renderComponent({
      targetFacility: { url: 'http://localhost/test', id: 'id_facility' },
    });
    const usernameTextbox = screen.getByTestId('usernameTextbox');
    const usernameInput = usernameTextbox.querySelector('input');
    fireEvent.change(usernameInput, { target: { value: 'other_user' } });
    fireEvent.click(screen.getByTestId('continueButton'));
    expect(remoteFacilityUsers).toHaveBeenCalledWith(
      'http://localhost/test',
      'id_facility',
      'other_user',
    );
  });

  it(`clicking the back button sends the back event to the state machine`, () => {
    renderComponent();
    fireEvent.click(screen.getByTestId('backButton'));
    expect(sendMachineEvent).toHaveBeenCalledWith({
      type: 'BACK',
    });
  });
});