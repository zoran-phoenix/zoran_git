import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute, redirect } from "@tanstack/react-router"
import { useState } from "react"
import { UsersService, type UserPublic } from "@/client"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog"

export const Route = createFileRoute("/_layout/admin")({
  component: Admin,
  beforeLoad: async () => {
    const { data: user } = await UsersService.readUserMe()
    if (!user.is_superuser) throw redirect({ to: "/" })
  },
  head: () => ({ meta: [{ title: "账号管理 - 物流工作台" }] }),
})

function Admin() {
  const cache = useQueryClient()
  const { data } = useQuery({ queryKey: ["users"], queryFn: async () => (await UsersService.readUsers()).data })
  const [form, setForm] = useState<"create" | UserPublic | null>(null)
  const [error, setError] = useState<string | null>(null)
  const mutation = useMutation({
    mutationFn: async ({ user, values }: { user: UserPublic | null, values: { email?: string, password?: string, full_name?: string, is_active?: boolean } }) => {
      if (user) return UsersService.updateUser({ path: { user_id: user.id }, body: values })
      if (!values.email || !values.password) throw new Error("邮箱和初始密码不能为空")
      return UsersService.createUser({ body: { email: values.email, password: values.password, full_name: values.full_name } })
    },
    onSuccess: () => { setForm(null); setError(null); cache.invalidateQueries({ queryKey: ["users"] }) },
    onError: () => setError("操作失败，请检查输入和账号状态后重试"),
  })
  return <div className="identity-surface flex flex-col gap-6">
    <div className="flex flex-wrap items-center justify-between gap-4">
      <div><h1 className="text-2xl font-bold">账号管理</h1><p className="text-muted-foreground">开通普通账号、停用账号和重置初始密码</p></div>
      <Button onClick={() => { setError(null); setForm("create") }}>开通账号</Button>
    </div>
    {error && <p role="alert" className="text-destructive">{error}</p>}
    <div className="overflow-x-auto"><table className="w-full text-left text-sm">
      <thead><tr><th className="p-3">邮箱</th><th className="p-3">姓名</th><th className="p-3">状态</th><th className="p-3">操作</th></tr></thead>
      <tbody>{data?.data.map(user => <tr key={user.id} className="border-t">
        <td className="p-3">{user.email}</td><td className="p-3">{user.full_name}</td>
        <td className="p-3">{user.is_superuser ? "管理员" : user.is_active ? "已启用" : "已停用"}{user.must_change_password && " · 待改密"}</td>
        <td className="flex gap-2 p-3">{!user.is_superuser && <>
          <Button variant="outline" disabled={mutation.isPending} onClick={() => mutation.mutate({ user, values: { is_active: !user.is_active } })}>{user.is_active ? "停用" : "启用"}</Button>
          <Button variant="outline" onClick={() => { setError(null); setForm(user) }}>重置密码</Button>
        </>}</td>
      </tr>)}</tbody>
    </table></div>
    <Dialog open={form !== null} onOpenChange={open => { if (!open) setForm(null) }}>
      <DialogContent className="identity-surface max-h-[90svh] overflow-y-auto">
        <DialogHeader><DialogTitle>{form === "create" ? "开通账号" : "重置密码"}</DialogTitle><DialogDescription>账号下次登录必须修改初始密码，旧会话立即失效</DialogDescription></DialogHeader>
        <form className="grid gap-4" onSubmit={event => {
          event.preventDefault()
          const values = new FormData(event.currentTarget)
          const password = values.get("password")
          if (typeof password !== "string") throw new Error("缺少初始密码")
          if (form === "create") {
            const email = values.get("email"), full_name = values.get("full_name")
            if (typeof email !== "string" || typeof full_name !== "string") throw new Error("缺少账号资料")
            mutation.mutate({ user: null, values: { email, full_name, password } })
          } else if (form) mutation.mutate({ user: form, values: { password } })
        }}>
          {form === "create" && <>
            <Label htmlFor="account-email">邮箱</Label><Input id="account-email" name="email" type="email" required autoComplete="off" />
            <Label htmlFor="account-name">姓名</Label><Input id="account-name" name="full_name" autoComplete="off" />
          </>}
          <Label htmlFor="account-password">{form === "create" ? "初始密码" : "新初始密码"}</Label>
          <Input id="account-password" name="password" type="password" required minLength={8} maxLength={128} autoComplete="new-password" />
          <Button type="submit" disabled={mutation.isPending}>{form === "create" ? "开通" : "确认重置"}</Button>
        </form>
      </DialogContent>
    </Dialog>
  </div>
}
