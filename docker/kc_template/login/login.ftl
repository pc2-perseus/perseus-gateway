<#import "template.ftl" as layout>
<@layout.registrationLayout
    displayMessage=!messagesPerField.existsError('username','password')
    displayInfo=false;
    section
>
    <#if section = "header">
        ${msg("loginTitle")}
    <#elseif section = "form">
        <div id="kc-form">
            <div id="kc-form-wrapper">
                <#if realm.password>
                    <form id="kc-form-login" onsubmit="login.disabled = true; return true;" action="${url.loginAction}" method="post">
                        <#if !usernameHidden??>
                            <div>
                                <label for="username">${msg("username")}</label>
                                <input
                                    id="username"
                                    name="username"
                                    type="text"
                                    value="${(login.username!'')}"
                                    autofocus
                                    autocomplete="username"
                                    aria-invalid="<#if messagesPerField.existsError('username','password')>true</#if>"
                                    dir="ltr"
                                />
                            </div>
                        </#if>

                        <div>
                            <label for="password">${msg("password")}</label>
                            <div dir="ltr">
                                <input
                                    id="password"
                                    name="password"
                                    type="password"
                                    autocomplete="current-password"
                                    aria-invalid="<#if messagesPerField.existsError('username','password')>true</#if>"
                                />
                                <button
                                    data-password-toggle
                                    type="button"
                                    aria-label="${msg('showPassword')}"
                                    aria-controls="password"
                                    data-icon-show="fa-eye"
                                    data-icon-hide="fa-eye-slash"
                                    data-label-show="${msg('showPassword')}"
                                    data-label-hide="${msg('hidePassword')}"
                                >
                                    <i aria-hidden="true"></i>
                                </button>
                            </div>
                            <#if messagesPerField.existsError('username','password')>
                                <span id="input-error" class="kc-feedback kc-feedback-error kc-field-error">
                                    ${kcSanitize(messagesPerField.getFirstError('username','password'))?no_esc}
                                </span>
                            </#if>
                        </div>

                        <div id="kc-form-options">
                            <#if realm.rememberMe && !usernameHidden??>
                                <div>
                                    <label for="rememberMe">
                                        <input
                                            id="rememberMe"
                                            name="rememberMe"
                                            type="checkbox"
                                            <#if login.rememberMe??>checked</#if>
                                        />
                                        ${msg("rememberMe")}
                                    </label>
                                </div>
                            </#if>
                        </div>

                        <div id="kc-form-buttons">
                            <input
                                type="hidden"
                                id="id-hidden-input"
                                name="credentialId"
                                <#if auth.selectedCredential?has_content>value="${auth.selectedCredential}"</#if>
                            />
                            <button id="kc-login" type="submit" name="login">${msg("login")}</button>
                        </div>
                    </form>
                </#if>
            </div>
        </div>
        <script type="module" src="${url.resourcesPath}/js/passwordVisibility.js"></script>
    <#elseif section = "socialProviders">
        <#if realm.password && social.providers?? && social.providers?has_content>
            <div id="kc-social-providers">
                <hr />
                <h2>${msg("socialProviders")}</h2>
                <ul>
                    <#list social.providers as p>
                        <li>
                            <a href="${p.loginUrl}" id="social-${p.alias}">
                                ${p.displayName!}
                            </a>
                        </li>
                    </#list>
                </ul>
            </div>
        </#if>
    </#if>
</@layout.registrationLayout>
