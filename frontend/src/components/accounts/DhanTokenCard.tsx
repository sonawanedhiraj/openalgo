import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2 } from 'lucide-react'
import { useState } from 'react'
import { webClient } from '@/api/client'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

interface DhanTokenStatus {
  status: string
  configured: boolean
  client_id: string | null
  expires_at: string | null
}

const URL = '/api/dhan-token'
const KEY = ['dhan-token']

function errorText(err: unknown): string {
  return (
    (err as { response?: { data?: { message?: string } } })?.response?.data?.message ||
    'Request failed'
  )
}

/**
 * Dhan data-API token setup (issue #804). The client ID, PIN and TOTP key are
 * stored encrypted on the server, which logs in with them whenever a download
 * needs a new 24 h token. The PIN, key and token are never sent back here.
 */
export function DhanTokenCard() {
  const queryClient = useQueryClient()
  const [editing, setEditing] = useState(false)
  const [clientId, setClientId] = useState('')
  const [pin, setPin] = useState('')
  const [secret, setSecret] = useState('')

  const { data } = useQuery({
    queryKey: KEY,
    queryFn: async () => (await webClient.get<DhanTokenStatus>(URL)).data,
  })
  const onSuccess = (next: DhanTokenStatus) => queryClient.setQueryData(KEY, next)

  const save = useMutation({
    mutationFn: async () =>
      (
        await webClient.post<DhanTokenStatus>(URL, {
          client_id: clientId,
          pin,
          totp_secret: secret,
        })
      ).data,
    onSuccess: (next) => {
      onSuccess(next)
      setPin('')
      setSecret('')
      setEditing(false)
    },
  })
  const generate = useMutation({
    mutationFn: async () => (await webClient.post<DhanTokenStatus>(`${URL}/generate`)).data,
    onSuccess,
  })
  const remove = useMutation({
    mutationFn: async () => (await webClient.delete<DhanTokenStatus>(URL)).data,
    onSuccess,
  })

  if (!data) return null

  const expires = data.expires_at ? new Date(data.expires_at) : null
  const valid = expires !== null && expires.getTime() > Date.now()
  const showForm = editing || !data.configured
  const error = save.error || generate.error || remove.error

  return (
    <Card data-testid="dhan-token-card">
      <CardHeader>
        <CardTitle className="text-base">Dhan data token</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <p className="text-sm text-muted-foreground">
          Used only to download options history. A new 24-hour token is generated when a download
          needs one.
        </p>
        {showForm ? (
          <form
            className="space-y-3"
            autoComplete="off"
            onSubmit={(e) => {
              e.preventDefault()
              save.mutate()
            }}
          >
            <div className="grid gap-3 sm:grid-cols-3">
              <div>
                <Label htmlFor="dhan-client-id">Dhan client ID</Label>
                <Input
                  id="dhan-client-id"
                  inputMode="numeric"
                  autoComplete="off"
                  value={clientId}
                  onChange={(e) => setClientId(e.target.value)}
                />
              </div>
              <div>
                <Label htmlFor="dhan-pin">Dhan PIN</Label>
                <Input
                  id="dhan-pin"
                  type="password"
                  inputMode="numeric"
                  autoComplete="new-password"
                  value={pin}
                  onChange={(e) => setPin(e.target.value)}
                />
              </div>
              <div>
                <Label htmlFor="dhan-totp">TOTP setup key</Label>
                <Input
                  id="dhan-totp"
                  type="password"
                  autoComplete="new-password"
                  value={secret}
                  onChange={(e) => setSecret(e.target.value)}
                />
              </div>
            </div>
            <p className="text-xs text-muted-foreground">
              The setup key is the text code shown with the QR under Setup TOTP on Dhan Web. Stored
              encrypted on this server and never shown again.
            </p>
            <div className="flex gap-2">
              <Button
                type="submit"
                size="sm"
                disabled={save.isPending || !clientId || !pin || !secret}
              >
                {save.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                Save
              </Button>
              {data.configured && (
                <Button type="button" variant="ghost" size="sm" onClick={() => setEditing(false)}>
                  Cancel
                </Button>
              )}
            </div>
          </form>
        ) : (
          <>
            <p className="text-sm">
              Client <span className="font-mono">{data.client_id}</span> ·{' '}
              {valid ? `token valid until ${expires.toLocaleString()}` : 'no valid token yet'}
            </p>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" onClick={() => generate.mutate()} disabled={generate.isPending}>
                {generate.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                Generate now
              </Button>
              <Button size="sm" variant="outline" onClick={() => setEditing(true)}>
                Replace login
              </Button>
              <Button
                size="sm"
                variant="ghost"
                onClick={() => remove.mutate()}
                disabled={remove.isPending}
              >
                Remove
              </Button>
            </div>
          </>
        )}
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {errorText(error)}
          </p>
        )}
      </CardContent>
    </Card>
  )
}
