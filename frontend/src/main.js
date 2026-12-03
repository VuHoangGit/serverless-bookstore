import { Amplify } from "aws-amplify";
import {
  confirmSignUp,
  fetchAuthSession,
  getCurrentUser,
  resendSignUpCode,
  signIn,
  signOut,
  signUp
} from "aws-amplify/auth";
import { cognitoUserPoolsTokenProvider } from "aws-amplify/auth/cognito";
import { sessionStorage } from "aws-amplify/utils";
import { config, isConfigured } from "./config.js";

const elements = {
  accountLabel: document.querySelector("#account-label"),
  addBookPanel: document.querySelector("#add-book-panel"),
  authPanel: document.querySelector("#auth-panel"),
  bookCount: document.querySelector("#book-count"),
  bookForm: document.querySelector("#book-form"),
  bookList: document.querySelector("#book-list"),
  confirmForm: document.querySelector("#confirm-form"),
  emptyState: document.querySelector("#empty-state"),
  notice: document.querySelector("#notice"),
  resendCodeButton: document.querySelector("#resend-code-button"),
  searchInput: document.querySelector("#search-input"),
  showSignIn: document.querySelector("#show-sign-in"),
  showSignUp: document.querySelector("#show-sign-up"),
  signInForm: document.querySelector("#sign-in-form"),
  signOutButton: document.querySelector("#sign-out-button"),
  signUpForm: document.querySelector("#sign-up-form")
};

const SESSION_AUTH_ERROR_NAMES = new Set([
  "NotAuthorizedException",
  "UserUnAuthenticatedException"
]);

let currentUser = null;
let books = [];
let pendingConfirmationEmail = "";

function setNotice(message, kind = "info") {
  elements.notice.textContent = message;
  elements.notice.dataset.kind = kind;
  elements.notice.hidden = !message;
}

function errorMessage(error) {
  if (error?.name === "NotAuthorizedException") {
    return "The email or password is incorrect.";
  }
  if (error?.name === "UsernameExistsException") {
    return "An account already exists for this email.";
  }
  if (error?.name === "CodeMismatchException") {
    return "That verification code is incorrect. Check the email and try again.";
  }
  if (error?.name === "ExpiredCodeException") {
    return "That verification code has expired. Use Resend code to request a new one.";
  }
  return error instanceof Error ? error.message : "Something went wrong. Please try again.";
}

function clearSignedInState() {
  currentUser = null;
  renderAccount();
  renderBooks();
}

async function endExpiredSession() {
  try {
    await signOut();
  } finally {
    clearSignedInState();
  }
}

function showAuthMode(mode) {
  const isSignUp = mode === "sign-up";
  elements.signInForm.hidden = isSignUp;
  elements.signUpForm.hidden = !isSignUp;
  elements.confirmForm.hidden = true;
  elements.showSignIn.classList.toggle("is-active", !isSignUp);
  elements.showSignUp.classList.toggle("is-active", isSignUp);
  document.querySelector("#auth-title").textContent = isSignUp ? "Create your account" : "Welcome back";
}

function showConfirmationForm(email) {
  pendingConfirmationEmail = email;
  elements.signInForm.hidden = true;
  elements.signUpForm.hidden = true;
  elements.confirmForm.hidden = false;
  elements.showSignIn.classList.remove("is-active");
  elements.showSignUp.classList.remove("is-active");
  document.querySelector("#auth-title").textContent = "Verify your email";
  elements.confirmForm.querySelector("input").focus();
}

function renderAccount() {
  const isSignedIn = Boolean(currentUser);
  elements.authPanel.hidden = isSignedIn;
  elements.addBookPanel.hidden = !isSignedIn;
  elements.signOutButton.hidden = !isSignedIn;
  elements.accountLabel.textContent = currentUser ? currentUser.username : "";
}

function makeBookCard(book) {
  const article = document.createElement("article");
  article.className = "book-card";

  const cover = document.createElement("div");
  cover.className = "book-cover";
  const image = document.createElement("img");
  image.src = book.imageUrl || "/book-placeholder.svg";
  image.alt = `Cover of ${book.title || "untitled book"}`;
  image.loading = "lazy";
  image.addEventListener("error", () => {
    if (image.dataset.fallbackUsed !== "true") {
      image.dataset.fallbackUsed = "true";
      image.src = book.originalImageUrl || "/book-placeholder.svg";
    } else if (!image.src.endsWith("/book-placeholder.svg")) {
      image.src = "/book-placeholder.svg";
    }
  });
  cover.append(image);

  const details = document.createElement("div");
  details.className = "book-details";
  const title = document.createElement("h3");
  title.textContent = book.title || "Untitled";
  const author = document.createElement("p");
  author.className = "book-author";
  author.textContent = book.author || "Unknown author";
  const description = document.createElement("p");
  description.className = "book-description";
  description.textContent = book.description || "A new addition to the community shelf.";
  const footer = document.createElement("div");
  footer.className = "book-card-footer";
  const price = document.createElement("span");
  price.className = "book-price";
  price.textContent = new Intl.NumberFormat(undefined, {
    maximumFractionDigits: 2
  }).format(Number(book.price) || 0);
  footer.append(price);

  if (currentUser && book.ownerSub === currentUser.userId) {
    const deleteButton = document.createElement("button");
    deleteButton.className = "button button-danger";
    deleteButton.type = "button";
    deleteButton.textContent = "Delete";
    deleteButton.setAttribute("aria-label", `Delete ${book.title || "this book"}`);
    deleteButton.addEventListener("click", () => deleteBook(book));
    footer.append(deleteButton);
  }

  details.append(title, author, description, footer);
  article.append(cover, details);
  return article;
}

function renderBooks() {
  const query = elements.searchInput.value.trim().toLocaleLowerCase();
  const visibleBooks = books.filter((book) =>
    `${book.title ?? ""} ${book.author ?? ""}`.toLocaleLowerCase().includes(query)
  );
  elements.bookList.replaceChildren(...visibleBooks.map(makeBookCard));
  elements.bookCount.textContent = `${visibleBooks.length} ${visibleBooks.length === 1 ? "book" : "books"}`;
  elements.emptyState.hidden = visibleBooks.length > 0;
}

async function loadBooks() {
  try {
    const response = await fetch(`${config.apiBaseUrl}/books`);
    if (!response.ok) {
      throw new Error("The catalogue could not be loaded.");
    }
    books = await response.json();
    renderBooks();
  } catch (error) {
    setNotice(errorMessage(error), "error");
  }
}

async function apiRequest(path, options = {}) {
  const headers = new Headers(options.headers ?? {});
  const request = { ...options, headers };
  if (options.body && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }

  if (options.authenticated) {
    let session;
    try {
      session = await fetchAuthSession();
    } catch (error) {
      if (!SESSION_AUTH_ERROR_NAMES.has(error?.name)) {
        throw error;
      }
      if (error.name === "NotAuthorizedException") {
        await endExpiredSession();
      } else {
        clearSignedInState();
      }
      throw new Error("Your session has expired. Sign in again to continue.");
    }
    const idToken = session.tokens?.idToken?.toString();
    if (!idToken) {
      clearSignedInState();
      throw new Error("Your session has expired. Sign in again to continue.");
    }
    headers.set("Authorization", `Bearer ${idToken}`);
  }
  delete request.authenticated;

  const response = await fetch(`${config.apiBaseUrl}${path}`, request);
  if (response.status === 401 && options.authenticated) {
    await endExpiredSession();
    throw new Error("Your session has expired. Sign in again to continue.");
  }

  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(body.error || `Request failed (${response.status}).`);
  }
  return body;
}

async function deleteBook(book) {
  if (!window.confirm(`Delete "${book.title}" from the community shelf?`)) {
    return;
  }
  try {
    await apiRequest(`/books/${encodeURIComponent(book.id)}`, {
      method: "DELETE",
      authenticated: true
    });
    setNotice("Book deleted.", "success");
    await loadBooks();
  } catch (error) {
    setNotice(errorMessage(error), "error");
  }
}

async function addBook(event) {
  event.preventDefault();
  const submitButton = elements.bookForm.querySelector('button[type="submit"]');
  submitButton.disabled = true;
  setNotice("Uploading the cover and saving the book…");

  try {
    const formData = new FormData(elements.bookForm);
    const image = formData.get("image");
    if (!(image instanceof File) || !image.size) {
      throw new Error("Choose a JPG or PNG cover image.");
    }

    const upload = await apiRequest("/books/upload-url", {
      method: "POST",
      authenticated: true,
      body: JSON.stringify({ contentType: image.type })
    });
    const s3Form = new FormData();
    for (const [name, value] of Object.entries(upload.fields)) {
      s3Form.append(name, value);
    }
    s3Form.append("file", image);
    const uploadResponse = await fetch(upload.uploadUrl, {
      method: "POST",
      body: s3Form
    });
    if (!uploadResponse.ok) {
      throw new Error("The image upload was rejected. Choose a JPG or PNG under 5 MiB.");
    }

    await apiRequest("/books", {
      method: "POST",
      authenticated: true,
      body: JSON.stringify({
        id: upload.id,
        title: formData.get("title"),
        author: formData.get("author"),
        price: formData.get("price"),
        description: formData.get("description"),
        contentType: image.type
      })
    });
    elements.bookForm.reset();
    setNotice("Your book is on the shelf.", "success");
    await loadBooks();
  } catch (error) {
    setNotice(errorMessage(error), "error");
  } finally {
    submitButton.disabled = false;
  }
}

async function initialize() {
  if (!isConfigured) {
    setNotice("Storefront configuration is missing. Build and publish the app using the deployment instructions.", "error");
    elements.authPanel.hidden = true;
    return;
  }

  cognitoUserPoolsTokenProvider.setKeyValueStorage(sessionStorage);
  Amplify.configure({
    Auth: {
      Cognito: {
        userPoolId: config.userPoolId,
        userPoolClientId: config.userPoolClientId,
        loginWith: { email: true }
      }
    }
  });

  elements.resendCodeButton.addEventListener("click", async () => {
    try {
      await resendSignUpCode({ username: pendingConfirmationEmail });
      setNotice("A new verification code was sent to your email.", "success");
    } catch (error) {
      setNotice(errorMessage(error), "error");
    }
  });

  await loadBooks();
  try {
    currentUser = await getCurrentUser();
  } catch (error) {
    if (!SESSION_AUTH_ERROR_NAMES.has(error?.name)) {
      throw error;
    }
    if (error.name === "NotAuthorizedException") {
      await endExpiredSession();
    } else {
      currentUser = null;
    }
  }
  renderAccount();
  renderBooks();
}

elements.showSignIn.addEventListener("click", () => showAuthMode("sign-in"));
elements.showSignUp.addEventListener("click", () => showAuthMode("sign-up"));
elements.searchInput.addEventListener("input", renderBooks);
elements.bookForm.addEventListener("submit", addBook);

elements.signInForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const formData = new FormData(elements.signInForm);
  const email = String(formData.get("email"));
  try {
    const result = await signIn({
      username: email,
      password: String(formData.get("password"))
    });
    if (result.nextStep.signInStep === "CONFIRM_SIGN_UP") {
      showConfirmationForm(email);
      setNotice("Verify your email before signing in.", "success");
      return;
    }
    if (result.nextStep.signInStep !== "DONE") {
      throw new Error("This sign-in flow requires an additional step that is not configured.");
    }
    currentUser = await getCurrentUser();
    renderAccount();
    renderBooks();
    elements.signInForm.reset();
    setNotice("You are signed in.", "success");
  } catch (error) {
    setNotice(errorMessage(error), "error");
  }
});

elements.signUpForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const formData = new FormData(elements.signUpForm);
  const email = String(formData.get("email")).trim();
  try {
    const result = await signUp({
      username: email,
      password: String(formData.get("password")),
      options: { userAttributes: { email } }
    });
    if (result.nextStep.signUpStep === "CONFIRM_SIGN_UP") {
      showConfirmationForm(email);
      setNotice("Check your email for the verification code.", "success");
    } else {
      showAuthMode("sign-in");
      setNotice("Account created. You can now sign in.", "success");
    }
  } catch (error) {
    setNotice(errorMessage(error), "error");
  }
});

elements.confirmForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const formData = new FormData(elements.confirmForm);
  try {
    await confirmSignUp({
      username: pendingConfirmationEmail,
      confirmationCode: String(formData.get("code")).trim()
    });
    elements.confirmForm.reset();
    showAuthMode("sign-in");
    document.querySelector("#sign-in-email").value = pendingConfirmationEmail;
    setNotice("Email verified. Sign in to continue.", "success");
  } catch (error) {
    setNotice(errorMessage(error), "error");
  }
});

elements.signOutButton.addEventListener("click", async () => {
  try {
    await signOut();
    currentUser = null;
    renderAccount();
    renderBooks();
    setNotice("You have signed out.", "success");
  } catch (error) {
    setNotice(errorMessage(error), "error");
  }
});

void initialize().catch((error) => {
  setNotice(errorMessage(error), "error");
});
