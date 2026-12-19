import { computed } from 'vue';
import { render, screen, fireEvent } from '@testing-library/vue';
import ConfirmMerge from '../ConfirmMerge';

const sendMachineEvent = jest.fn();

function renderComponent() {
  render(ConfirmMerge, {
    provide: {
      changeFacilityService: {
        send: sendMachineEvent,
      },
    },
  });
}

describe(`ChangeFacility/ConfirmMerge`, () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it(`smoke test`, () => {
    renderComponent();
    expect(screen.getByRole('heading', { name: /merge accounts/i })).toBeInTheDocument();
  });

  it('continue is disabled until merging is accepted', async () => {
    renderComponent();
    const checkbox = screen.getByRole('checkbox');
    const continueButton = screen.getByRole('button', { name: /continue/i });
    expect(continueButton).toBeDisabled();
    fireEvent.click(checkbox);
    expect(continueButton).not.toBeDisabled();
  });

  it(`clicking continue button sends the continue event to the state machine`, async () => {
    renderComponent();
    const continueButton = screen.getByRole('button', { name: /continue/i });
    expect(sendMachineEvent).not.toHaveBeenCalled();

    const checkbox = screen.getByRole('checkbox');
    fireEvent.click(checkbox);
    await screen.getByRole('button', { name: /continue/i }).click();
    expect(sendMachineEvent).toHaveBeenCalledWith({
      type: 'CONTINUE',
    });
  });

  it(`clicking the back button sends the back event to the state machine`, () => {
    renderComponent();
    fireEvent.click(screen.getByRole('button', { name: /back/i }));
    expect(sendMachineEvent).toHaveBeenCalledWith({
      type: 'BACK',
    });
  });
});