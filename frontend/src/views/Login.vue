<template>
  <v-container fluid class="fill-height d-flex align-center flex-wrap">
    <v-row class="align-center justify-center">
      <v-col cols="12" sm="8" md="6" lg="4">
        <v-card class="elevation-4">
          <v-card-title class="text-center text-headline-large py-4">
            Login
          </v-card-title>
          
          <v-card-text>
            <v-form @submit.prevent="handleLogin" ref="form" aria-labelledby="login-title">
              <h2 id="login-title" class="sr-only">Login form</h2>
              <v-text-field
                v-model="credentials.username"
                label="Username"
                prepend-inner-icon="mdi-account"
                variant="outlined"
                :rules="[rules.required]"
                required
                autocomplete="username"
                autofocus
                :aria-describedby="error ? 'login-error' : undefined"
              ></v-text-field>
              
              <v-text-field
                v-model="credentials.password"
                label="Password"
                prepend-inner-icon="mdi-lock"
                variant="outlined"
                type="password"
                :rules="[rules.required]"
                required
                autocomplete="current-password"
                :aria-describedby="error ? 'login-error' : undefined"
              ></v-text-field>
              
              <v-alert
                v-if="error"
                type="error"
                variant="tonal"
                class="mb-4"
                id="login-error"
              >
                {{ error }}
              </v-alert>
              
              <v-btn
                type="submit"
                color="primary"
                variant="flat"
                block
                size="large"
                prepend-icon="mdi-login"
                :loading="loading"
                :disabled="loading"
              >
                Log in
              </v-btn>
            </v-form>
            <p class="text-body-small text-center text-medium-emphasis mt-4 mb-0">
              Information on how your data is processed:
              <a href="/static/datenschutz.html#en-data-archive">Privacy policy</a>
            </p>
          </v-card-text>
          
          <v-card-actions class="justify-center pb-4">
            <p class="text-body-small text-center text-medium-emphasis mb-0">
              Forgot your password? Observatory accounts are managed centrally &ndash;
              please contact the observatory team.
            </p>
          </v-card-actions>
        </v-card>
      </v-col>
    </v-row>
  </v-container>
</template>

<script setup>
import { ref, reactive } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/store/auth'
import { useNotifyStore } from '@/store/notify'

const router = useRouter()
const authStore = useAuthStore()
const notify = useNotifyStore()

const form = ref(null)
const loading = ref(false)
const error = ref('')

const credentials = reactive({
  username: '',
  password: ''
})

const rules = {
  required: v => !!v || 'This field is required'
}

const handleLogin = async () => {
  const { valid } = await form.value.validate()
  
  if (!valid) return
  
  loading.value = true
  error.value = ''
  
  try {
    await authStore.login(credentials)
    const next = router.currentRoute.value.query.next || '/'
    notify.success(`Welcome${authStore.username ? `, ${authStore.username}` : ''}`)
    router.push(next)
  } catch (err) {
    error.value = err.message || 'Login failed. Please check your credentials.'
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.fill-height {
  min-height: 100vh;
}
</style> 