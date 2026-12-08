import { AxiosError } from "axios"
import { createFileRoute, redirect } from "@tanstack/react-router"
import { UsersService } from "@/client"
import { AuthLayout } from "@/components/Common/AuthLayout"
import ChangePassword from "@/components/UserSettings/ChangePassword"
import { Button } from "@/components/ui/button"
import useAuth, { isLoggedIn } from "@/hooks/useAuth"

export const Route = createFileRoute("/change-password")({
  beforeLoad: async () => {
    if (!isLoggedIn()) throw redirect({ to: "/login" })
    const { data: user } = await UsersService.readUserMe().catch((error: unknown) => {
      if (!(error instanceof AxiosError) || error.response?.status !== 401) throw error
      localStorage.removeItem("access_token")
      throw redirect({ to: "/login" })
    })
    if (!user.must_change_password) throw redirect({ to: "/" })
  },
  component: FirstPasswordChange,
})

function FirstPasswordChange() {
  const { logout } = useAuth()
  return <AuthLayout>
    <div className="identity-surface">
      <h1 className="text-xl font-semibold">首次登录或密码已重置，请先修改密码</h1>
      <p className="my-3 text-muted-foreground">修改后需重新登录</p>
      <ChangePassword />
      <Button variant="outline" className="mt-4" onClick={logout}>退出登录</Button>
    </div>
  </AuthLayout>
}
