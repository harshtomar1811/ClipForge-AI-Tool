import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { request, type Schemas } from '@/api/client'

export type Platform = Schemas['PlatformRead']
export type PlatformName = Platform['name']
export type Account = Schemas['AccountRead']
export type AccountState = Schemas['AccountStateRead']
export type Post = Schemas['PostRead']
export type PostDetail = Schemas['PostDetail']
export type PostStatus = Post['status']
export type PostOptions = Required<Schemas['PostOptions']>
export type PostSave = Omit<Schemas['PostSave'], 'options'> & { options: PostOptions }
export type Approval = Schemas['ApproveRequest']

const accountsKey = ['accounts'] as const
const postsKey = ['posts'] as const

/** Posts that wait for a decision or for your hands. */
const NEEDS_YOU: PostStatus[] = ['your_turn', 'missed', 'unclear', 'failed']

export function needsYou(post: Post) {
  return NEEDS_YOU.includes(post.status)
}

function isDueSoon(post: Post) {
  if (post.status !== 'planned' || post.due_at === null) return false
  return new Date(post.due_at).getTime() - Date.now() < 60_000
}

export function usePlatforms() {
  return useQuery({
    queryKey: ['platforms'],
    queryFn: ({ signal }) => request<Platform[]>('/platforms', { signal }),
    staleTime: 60_000,
  })
}

export function useAccounts() {
  return useQuery({
    queryKey: accountsKey,
    queryFn: ({ signal }) => request<Account[]>('/accounts', { signal }),
  })
}

/** Asks the platform itself, so it can take a moment. */
export function useAccountState(accountId: string | null) {
  return useQuery({
    queryKey: ['account-state', accountId],
    queryFn: ({ signal }) =>
      request<AccountState>(`/accounts/${accountId}/check`, { method: 'POST', signal }),
    enabled: accountId !== null,
    // Platforms count these questions.
    staleTime: 5 * 60_000,
    retry: false,
  })
}

/** Leaves ClipForge for the sign-in page of the platform. */
export function useConnect() {
  return useMutation({
    mutationFn: (platform: PlatformName) =>
      request<Schemas['ConnectAnswer']>(`/accounts/${platform}/connect`, { method: 'POST' }),
    onSuccess: ({ address }) => window.location.assign(address),
  })
}

export function useDisconnect() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (accountId: string) =>
      request<Schemas['GoodbyeRead']>(`/accounts/${accountId}`, { method: 'DELETE' }),
    onSettled: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: accountsKey }),
        client.invalidateQueries({ queryKey: postsKey }),
      ]),
  })
}

export function usePosts() {
  return useQuery({
    queryKey: postsKey,
    queryFn: ({ signal }) => request<Post[]>('/posts', { signal }),
    // The clock runs on the server, and posts begin by themselves.
    refetchInterval: (state) =>
      state.state.data?.some((post) => post.status === 'publishing' || isDueSoon(post))
        ? 2_000
        : 15_000,
  })
}

export function usePost(postId: string | undefined) {
  return useQuery({
    queryKey: [...postsKey, postId],
    queryFn: ({ signal }) => request<PostDetail>(`/posts/${postId}`, { signal }),
    enabled: postId !== undefined,
    refetchInterval: (state) => {
      const post = state.state.data
      if (post?.status === 'publishing') return 1_500
      if (post?.status !== 'planned') return false
      return isDueSoon(post) ? 1_000 : 15_000
    },
  })
}

type PostAction =
  | { type: 'save'; id?: string; post: PostSave }
  | { type: 'approve'; id: string; approval: Approval }
  | { type: 'take-back'; id: string }
  | { type: 'finish'; id: string; exists: boolean; link: string }

function send(action: PostAction) {
  switch (action.type) {
    case 'save':
      return request<PostDetail>(action.id ? `/posts/${action.id}` : '/posts', {
        method: action.id ? 'PUT' : 'POST',
        body: action.post,
      })
    case 'approve':
      return request<PostDetail>(`/posts/${action.id}/approve`, {
        method: 'POST',
        body: action.approval,
      })
    case 'take-back':
      return request<PostDetail>(`/posts/${action.id}/take-back`, { method: 'POST' })
    case 'finish':
      return request<PostDetail>(`/posts/${action.id}/finish`, {
        method: 'POST',
        body: { exists: action.exists, link: action.link },
      })
  }
}

/** Every change of a post answers with the whole post. */
export function useChangePost() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: send,
    onSuccess: (post) => client.setQueryData<PostDetail>([...postsKey, post.id], post),
    onSettled: () => client.invalidateQueries({ queryKey: postsKey }),
  })
}

export function useDeletePost() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (postId: string) => request<null>(`/posts/${postId}`, { method: 'DELETE' }),
    onSuccess: (_, postId) => client.removeQueries({ queryKey: [...postsKey, postId] }),
    onSettled: () => client.invalidateQueries({ queryKey: postsKey, exact: true }),
  })
}

export function postTextUrl(postId: string) {
  return `/api/v1/posts/${postId}/text`
}
