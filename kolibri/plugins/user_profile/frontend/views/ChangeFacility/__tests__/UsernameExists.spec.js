import { computed } from 'vue';
import { render, screen, fireEvent } from '@testing-library/vue';
import UsernameExists from '../UsernameExists';

const sendMachineEvent = jest.fn();

function renderComponent({ targetFacility, username } = {}) {
  render(UsernameExists, {
    provide: {
      changeFacilityService: {
        send: sendMachineEvent,
      },
      state: computed(() => ({
        value: {
          targetFacility,
          username,
        },
      })),
    },
  });
}

describe(`ChangeFacility/UsernameExists`, () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it(`smoke test`, () => {
    renderComponent();
    expect(screen.getByRole('heading', { name: /merge/i })).toBeInTheDocument();
  });

  it(`Show correct info`, () => {
    renderComponent({
      targetFacility: { name: 'Test Facility' },
      username: 'test1',
    });
    expect(
      screen.getByText(/An account with the username 'test1' already exists in the 'Test Facility' learning facility/),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Alternatively, you can create a new account and all your progress data will be moved to this new account/),
    ).toBeInTheDocument();
  });

  it(`shows the buttons`, () => {
    renderComponent();
    expect(screen.getByRole('button', { name: /merge/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /create new account/i })).toBeInTheDocument();
  });

  it(`clicking the merge button sends the merge event to the state machine`, () => {
    renderComponent();
    fireEvent.click(screen.getByRole('button', { name: /merge/i }));
    expect(sendMachineEvent).toHaveBeenCalledWith({
      type: 'MERGE',
    });
  });

  it(`clicking the create button sends the new event to the state machine`, () => {
    renderComponent();
    fireEvent.click(screen.getByRole('button', { name: /create new account/i }));
    expect(sendMachineEvent).toHaveBeenCalledWith({
      type: 'NEW',
    });
  });
});