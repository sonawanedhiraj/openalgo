import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { webClient } from '@/api/client'
import { DhanTokenCard } from '@/components/accounts/DhanTokenCard'
import { render, screen, userEvent, waitFor } from '@/test/test-utils'

type AxiosStub = ReturnType<typeof vi.fn>

const EMPTY = { status: 'success', configured: false, client_id: null, expires_at: null }
const READY = { ...EMPTY, configured: true, client_id: '1100000000' }

function renderCard() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <DhanTokenCard />
    </QueryClientProvider>
  )
}

describe('DhanTokenCard', () => {
  afterEach(() => vi.restoreAllMocks())

  it('saves the login and switches to the configured view', async () => {
    ;(vi.spyOn(webClient, 'get') as AxiosStub).mockResolvedValue({ data: EMPTY })
    const post = (vi.spyOn(webClient, 'post') as AxiosStub).mockResolvedValue({ data: READY })
    renderCard()

    await userEvent.type(await screen.findByLabelText('Dhan client ID'), '1100000000')
    await userEvent.type(screen.getByLabelText('Dhan PIN'), '1234')
    await userEvent.type(screen.getByLabelText('TOTP setup key'), 'ABCDEFGHIJKLMNOP')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))

    expect(post).toHaveBeenCalledWith('/api/dhan-token', {
      client_id: '1100000000',
      pin: '1234',
      totp_secret: 'ABCDEFGHIJKLMNOP',
    })
    expect(await screen.findByText(/no valid token yet/)).toBeInTheDocument()
    expect(screen.queryByLabelText('Dhan PIN')).not.toBeInTheDocument()
  })

  it('generates a token and shows its expiry', async () => {
    ;(vi.spyOn(webClient, 'get') as AxiosStub).mockResolvedValue({ data: READY })
    ;(vi.spyOn(webClient, 'post') as AxiosStub).mockResolvedValue({
      data: { ...READY, expires_at: new Date(Date.now() + 86_400_000).toISOString() },
    })
    renderCard()

    await userEvent.click(await screen.findByRole('button', { name: 'Generate now' }))
    expect(await screen.findByText(/token valid until/)).toBeInTheDocument()
  })

  it("shows Dhan's reason when the login fails", async () => {
    ;(vi.spyOn(webClient, 'get') as AxiosStub).mockResolvedValue({ data: READY })
    ;(vi.spyOn(webClient, 'post') as AxiosStub).mockRejectedValue({
      response: { data: { message: 'Dhan login failed (HTTP 200): Invalid TOTP' } },
    })
    renderCard()

    await userEvent.click(await screen.findByRole('button', { name: 'Generate now' }))
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('Invalid TOTP'))
  })
})
